from __future__ import annotations

import csv
import re
import sqlite3
from io import BytesIO, StringIO
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from shared.constants import SPREADSHEET_COURSE_ALIASES, SPREADSHEET_COURSE_LABELS
from shared.time_utils import age_group_for_age, season_label, standards_event_name
from spreadsheet.service import build_spreadsheet_payload
from standards.service import spreadsheet_cell_payload, spreadsheet_cut_rows

from .models import ExportAthlete, ExportSheet
from .repository import fetch_export_tab_specs, fetch_previous_best_rows, fetch_previous_course_season_id


_STANDARD_COLORS = {
    "B": "F4CCCC",
    "BB": "FFF2CC",
    "A": "D9EAD3",
    "AA": "CFE2F3",
    "AAA": "D9D2E9",
    "AAAA": "D0D0D0",
}
_THIN_BORDER = Border(
    left=Side(style="thin", color="000000"),
    right=Side(style="thin", color="000000"),
    top=Side(style="thin", color="000000"),
    bottom=Side(style="thin", color="000000"),
)
_DOUBLE_SIDE = Side(style="double", color="000000")
_MEDIUM_SIDE = Side(style="medium", color="808080")
_FORMULA_PREFIXES = ("=", "+", "-", "@")


def _safe_text(value: object) -> str:
    text = str(value or "")
    if text.lstrip().startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def _sheet_title(gender: str, swimmer_age: int) -> str:
    return f"{'Boys' if gender == 'M' else 'Girls'} {swimmer_age}"


def _athlete_age(athlete: dict[str, object]) -> int | None:
    value = athlete.get("current_swimmer_age")
    if value is None:
        value = athlete.get("swimmer_age")
    return int(value) if value is not None else None


def _previous_best_by_swimmer(
    rows: list[dict[str, object]],
    *,
    swimmer_ids: set[int],
    columns: list[str],
    gender: str,
) -> dict[int, dict[str, dict[str, object]]]:
    column_set = set(columns)
    result: dict[int, dict[str, dict[str, object]]] = {}
    for row in rows:
        swimmer_id = int(row["swimmer_id"])
        if swimmer_id not in swimmer_ids:
            continue
        event = standards_event_name(row)
        if event not in column_set:
            continue
        swimmer_best = result.setdefault(swimmer_id, {})
        existing = swimmer_best.get(event)
        seconds = float(row["time_seconds"])
        if existing is None or seconds < float(existing["time_seconds"]):
            swimmer_best[event] = spreadsheet_cell_payload(row, gender)
    return result


def _export_cut_rows(
    swimmer_age: int,
    gender: str,
    columns: list[str],
    *,
    course: str,
) -> list[dict[str, object]]:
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
    course = SPREADSHEET_COURSE_LABELS[course_code]
    course_aliases = SPREADSHEET_COURSE_ALIASES[course_code]
    previous_season_id = fetch_previous_course_season_id(
        connection,
        season_id=season_id,
        course_aliases=course_aliases,
    )
    payload_cache: dict[tuple[str, str], dict[str, object]] = {}
    sheets: list[ExportSheet] = []

    for spec in fetch_export_tab_specs(connection, season_id=season_id, course_aliases=course_aliases):
        gender = str(spec["gender"])
        swimmer_age = int(spec["swimmer_age"])
        age_group = age_group_for_age(swimmer_age)
        if age_group is None:
            continue
        cache_key = (gender, age_group)
        if cache_key not in payload_cache:
            payload_cache[cache_key] = build_spreadsheet_payload(
                connection,
                season_id=str(season_id),
                gender=gender,
                age_group=age_group,
                course=course_code,
            )
        payload = payload_cache[cache_key]
        columns = list(payload.get("columns") or [])
        athletes = [
            athlete
            for athlete in list(payload.get("athletes") or [])
            if _athlete_age(athlete) == swimmer_age
        ]
        if not columns or not athletes:
            continue

        swimmer_ids = {int(athlete["swimmer_id"]) for athlete in athletes}
        previous_best: dict[int, dict[str, dict[str, object]]] = {}
        if previous_season_id is not None:
            previous_rows = fetch_previous_best_rows(
                connection,
                previous_season_id=previous_season_id,
                gender=gender,
                swimmer_age=swimmer_age,
                course_aliases=course_aliases,
            )
            previous_best = _previous_best_by_swimmer(
                previous_rows,
                swimmer_ids=swimmer_ids,
                columns=columns,
                gender=gender,
            )

        active_meet_ids = {
            int(meet["meet_id"])
            for athlete in athletes
            for meet in list(athlete.get("meets") or [])
            if meet.get("participated")
        }
        export_athletes: list[ExportAthlete] = []
        for athlete in athletes:
            swimmer_id = int(athlete["swimmer_id"])
            export_athletes.append(
                {
                    "name": str(athlete.get("name") or "Unknown athlete"),
                    "previous_best": previous_best.get(swimmer_id, {}),
                    "season_best": dict(athlete.get("season_best") or {}),
                    "meets": [
                        dict(meet)
                        for meet in list(athlete.get("meets") or [])
                        if int(meet["meet_id"]) in active_meet_ids
                    ],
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
                "age_group": age_group,
                "columns": columns,
                "standard_rows": list(payload.get("standard_rows") or []),
                "cut_rows": _export_cut_rows(swimmer_age, gender, columns, course=course),
                "athletes": export_athletes,
            }
        )
    return sheets


def _sheet_rows(sheet: ExportSheet) -> list[list[str]]:
    columns = sheet["columns"]
    rows: list[list[str]] = [[sheet["title"], "Standards", *columns]]
    rows.extend(
        ["", str(row.get("label") or ""), *[str((row.get("cells") or {}).get(event) or "") for event in columns]]
        for row in sheet["standard_rows"]
    )
    rows.extend(
        ["", str(row.get("label") or ""), *[str((row.get("cells") or {}).get(event) or "") for event in columns]]
        for row in sheet["cut_rows"]
    )
    rows.append(["Athlete", "Meet", *columns])
    for athlete in sheet["athletes"]:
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


def render_current_view_xlsx(payload: dict[str, object]) -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    filters = dict(payload.get("filters") or {})
    columns = list(payload.get("columns") or [])
    age_label = ", ".join(str(value) for value in list(filters.get("age_groups") or []) if value) or filters.get("age_group")
    title = " · ".join(
        str(value)
        for value in (
            filters.get("season_label"),
            "Boys" if filters.get("gender") == "M" else "Girls",
            age_label,
            filters.get("course"),
        )
        if value
    )
    worksheet.title = _safe_filename(title)[:31]
    standard_rows = list(payload.get("standard_rows") or [])
    cut_rows = list(payload.get("top_cut_rows") or [])
    standards_end = max(1, 1 + len(standard_rows) + len(cut_rows))
    worksheet.merge_cells(start_row=1, start_column=1, end_row=standards_end, end_column=1)
    title_cell = worksheet.cell(1, 1, _safe_text(title))
    title_cell.font = Font(bold=True, size=18)
    title_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    worksheet.cell(1, 2, "Standards").font = Font(bold=True)
    for index, event in enumerate(columns, start=3):
        worksheet.cell(1, index, _safe_text(event)).font = Font(bold=True)

    row_index = 2
    for row in standard_rows:
        label = str(row.get("label") or "")
        base_label = label.split(" · ", 1)[0]
        worksheet.cell(row_index, 2, _safe_text(label))
        fill = PatternFill("solid", fgColor=_STANDARD_COLORS.get(base_label, "FFFFFF"))
        for index, event in enumerate(columns, start=3):
            worksheet.cell(row_index, index, _safe_text((row.get("cells") or {}).get(event) or ""))
        for cell in worksheet[row_index][1:]:
            cell.fill = fill
        row_index += 1

    for row in cut_rows:
        label = str(row.get("label") or "")
        championship = label.startswith("Age Groups") or label.startswith("Championships")
        regional = label.startswith("Regionals")
        worksheet.cell(row_index, 2, _safe_text(label)).font = Font(bold=championship, italic=regional)
        for index, event in enumerate(columns, start=3):
            value = (row.get("cells") or {}).get(event) or ""
            cell = worksheet.cell(row_index, index, _safe_text(value))
            cell.font = Font(bold=championship, italic=regional)
            if championship and value:
                cell.fill = PatternFill("solid", fgColor="FFF200")
        row_index += 1

    header_row = row_index
    for index, value in enumerate(["Athlete", "Meet", *columns], start=1):
        cell = worksheet.cell(header_row, index, _safe_text(value))
        cell.fill = PatternFill("solid", fgColor="000000")
        cell.font = Font(color="FFFFFF", bold=True)
    row_index += 1

    gray_fill = PatternFill("solid", fgColor="D9D9D9")
    athlete_rows: list[int] = []
    for athlete in list(payload.get("athletes") or []):
        athlete_rows.append(row_index)
        worksheet.cell(row_index, 1, _safe_text(athlete.get("name"))).font = Font(bold=True)
        worksheet.cell(row_index, 2, "Season Best")
        for index, event in enumerate(columns, start=3):
            cell_payload = (athlete.get("season_best") or {}).get(event)
            cell = worksheet.cell(row_index, index, _safe_text(_cell_time(cell_payload)))
            _apply_data_cell_style(cell, cell_payload)
        row_index += 1
        for meet in list(athlete.get("meets") or []):
            worksheet.cell(row_index, 2, _safe_text(meet.get("meet_name") or "Meet"))
            for index, event in enumerate(columns, start=3):
                cell_payload = (meet.get("cells") or {}).get(event)
                cell = worksheet.cell(row_index, index, _safe_text(_cell_time(cell_payload)))
                _apply_data_cell_style(cell, cell_payload)
            if not meet.get("participated"):
                for cell in worksheet[row_index][1:]:
                    cell.fill = gray_fill
            row_index += 1

    for row in worksheet.iter_rows(min_row=1, max_row=worksheet.max_row, min_col=1, max_col=len(columns) + 2):
        for cell in row:
            cell.border = _THIN_BORDER
            cell.alignment = Alignment(horizontal="center", vertical="center")
            if cell.column == 2:
                cell.border = Border(
                    left=cell.border.left,
                    right=_MEDIUM_SIDE,
                    top=cell.border.top,
                    bottom=cell.border.bottom,
                )
    for athlete_row in athlete_rows:
        for cell in worksheet[athlete_row]:
            cell.border = Border(
                left=cell.border.left,
                right=_MEDIUM_SIDE if cell.column == 2 else cell.border.right,
                top=_DOUBLE_SIDE,
                bottom=_DOUBLE_SIDE,
            )
        worksheet.row_dimensions[athlete_row].height = 22
    worksheet.freeze_panes = f"C{header_row + 1}"
    worksheet.column_dimensions["A"].width = 24
    worksheet.column_dimensions["B"].width = 32
    for index in range(3, 3 + len(columns)):
        worksheet.column_dimensions[get_column_letter(index)].width = 12
    worksheet.sheet_view.showGridLines = False
    worksheet.page_setup.orientation = "landscape"
    worksheet.page_setup.fitToWidth = 1
    worksheet.sheet_properties.pageSetUpPr.fitToPage = True
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def render_current_view_csv(payload: dict[str, object]) -> bytes:
    stream = StringIO()
    writer = csv.writer(stream)
    filters = dict(payload.get("filters") or {})
    columns = list(payload.get("columns") or [])
    age_label = ", ".join(str(value) for value in list(filters.get("age_groups") or []) if value) or filters.get("age_group")
    writer.writerow([filters.get("season_label"), filters.get("gender"), age_label, filters.get("course")])
    for row in list(payload.get("standard_rows") or []) + list(payload.get("top_cut_rows") or []):
        writer.writerow([
            "",
            _safe_text(row.get("label")),
            *[_safe_text((row.get("cells") or {}).get(event) or "") for event in columns],
        ])
    writer.writerow(["Swimmer", "Meet", *columns])
    for athlete in list(payload.get("athletes") or []):
        writer.writerow([
            _safe_text(athlete.get("name")),
            "Season Best",
            *[_safe_text(_cell_time((athlete.get("season_best") or {}).get(event))) for event in columns],
        ])
        for meet in list(athlete.get("meets") or []):
            writer.writerow([
                "",
                _safe_text(meet.get("meet_name") or "Meet"),
                *[_safe_text(_cell_time((meet.get("cells") or {}).get(event))) for event in columns],
            ])
    return stream.getvalue().encode("utf-8-sig")


def render_meet_entries_xlsx(payload: dict[str, object]) -> bytes:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Meet Entries"
    meet = dict(payload.get("meet") or {})
    events = list(payload.get("events") or [])
    entered = {
        (int(row["swimmer_id"]), str(row["event_key"]))
        for row in list(payload.get("entries") or [])
    }
    worksheet.append([_safe_text(meet.get("name")), _safe_text(meet.get("start_date")), *[_safe_text(event.get("label")) for event in events]])
    for cell in worksheet[1]:
        cell.fill = PatternFill("solid", fgColor="000000")
        cell.font = Font(color="FFFFFF", bold=True)
    gray_fill = PatternFill("solid", fgColor="D9D9D9")
    for swimmer in list(payload.get("swimmers") or []):
        participated = bool(swimmer.get("participated"))
        swimmer_id = int(swimmer["swimmer_id"])
        worksheet.append([
            _safe_text(swimmer.get("name")),
            _safe_text(swimmer.get("age_group") or ""),
            *[
                "X" if (swimmer_id, str(event["event_key"])) in entered else ""
                for event in events
            ],
        ])
        if not participated:
            for cell in worksheet[worksheet.max_row][2:]:
                cell.fill = gray_fill
    worksheet.freeze_panes = "C2"
    worksheet.column_dimensions["A"].width = 24
    worksheet.column_dimensions["B"].width = 12
    for index in range(3, 3 + len(events)):
        worksheet.column_dimensions[get_column_letter(index)].width = 13
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


def render_meet_entries_csv(payload: dict[str, object]) -> bytes:
    stream = StringIO()
    writer = csv.writer(stream)
    meet = dict(payload.get("meet") or {})
    events = list(payload.get("events") or [])
    entered = {
        (int(row["swimmer_id"]), str(row["event_key"]))
        for row in list(payload.get("entries") or [])
    }
    writer.writerow([meet.get("name"), meet.get("start_date"), *[event.get("label") for event in events]])
    writer.writerow(["Swimmer", "Age group", *[event.get("label") for event in events]])
    for swimmer in list(payload.get("swimmers") or []):
        swimmer_id = int(swimmer["swimmer_id"])
        writer.writerow([
            _safe_text(swimmer.get("name")),
            _safe_text(swimmer.get("age_group") or ""),
            *[
                "X" if (swimmer_id, str(event["event_key"])) in entered else ""
                for event in events
            ],
        ])
    return stream.getvalue().encode("utf-8-sig")


def _apply_data_cell_style(cell: object, payload: dict[str, object] | None) -> None:
    if not payload:
        return
    label = str(payload.get("standard_label") or "")
    if label in _STANDARD_COLORS:
        cell.fill = PatternFill("solid", fgColor=_STANDARD_COLORS[label])
    age_group_qualified = bool(payload.get("age_group_qualified"))
    regional_qualified = bool(payload.get("regional_qualified"))
    cell.font = Font(bold=age_group_qualified, italic=regional_qualified and not age_group_qualified)


def render_xlsx_export(sheets: list[ExportSheet]) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for sheet in sheets:
        worksheet = workbook.create_sheet(title=sheet["title"][:31])
        columns = sheet["columns"]
        standard_block_end = 1 + len(sheet["standard_rows"]) + len(sheet["cut_rows"])
        worksheet.merge_cells(start_row=1, start_column=1, end_row=standard_block_end, end_column=1)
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
                worksheet.cell(row_index, index, _safe_text((standard_row.get("cells") or {}).get(event) or ""))
            fill = PatternFill("solid", fgColor=_STANDARD_COLORS.get(label, "FFFFFF"))
            for cell in worksheet[row_index][1:]:
                cell.fill = fill
            row_index += 1

        for cut_row in sheet["cut_rows"]:
            label = str(cut_row.get("label") or "")
            label_cell = worksheet.cell(row_index, 2, _safe_text(label))
            label_cell.font = Font(bold=label == "Age Groups", italic=label == "Regionals")
            for index, event in enumerate(columns, start=3):
                value = (cut_row.get("cells") or {}).get(event) or ""
                cell = worksheet.cell(row_index, index, _safe_text(value))
                cell.font = Font(bold=label == "Age Groups", italic=label == "Regionals")
                if label == "Age Groups" and value:
                    cell.fill = PatternFill("solid", fgColor="FFF200")
            row_index += 1

        header_row = row_index
        headers = ["Athlete", "Meet", *columns]
        for index, value in enumerate(headers, start=1):
            cell = worksheet.cell(header_row, index, _safe_text(value))
            cell.fill = PatternFill("solid", fgColor="000000")
            cell.font = Font(color="FFFFFF", bold=True)
        row_index += 1

        athlete_start_rows: list[int] = []
        for athlete in sheet["athletes"]:
            athlete_start_rows.append(row_index)
            worksheet.cell(row_index, 1, _safe_text(athlete["name"])).font = Font(bold=True)
            worksheet.cell(row_index, 2, "Previous Best")
            for index, event in enumerate(columns, start=3):
                payload = athlete["previous_best"].get(event)
                cell = worksheet.cell(row_index, index, _safe_text(_cell_time(payload)))
                _apply_data_cell_style(cell, payload)
            row_index += 1

            for meet in athlete["meets"]:
                worksheet.cell(row_index, 2, _safe_text(meet.get("meet_name") or "Meet"))
                meet_cells = dict(meet.get("cells") or {})
                for index, event in enumerate(columns, start=3):
                    payload = meet_cells.get(event)
                    cell = worksheet.cell(row_index, index, _safe_text(_cell_time(payload)))
                    _apply_data_cell_style(cell, payload)
                row_index += 1

        for row in worksheet.iter_rows(min_row=1, max_row=worksheet.max_row, min_col=1, max_col=len(columns) + 2):
            for cell in row:
                cell.border = _THIN_BORDER
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=False)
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
            archive.writestr(f"{_safe_filename(sheet['title'])}.csv", "\ufeff" + text.getvalue())
    return buffer.getvalue()
