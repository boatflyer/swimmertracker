from __future__ import annotations

import csv


from io import BytesIO, StringIO


from openpyxl import Workbook

from openpyxl.styles import Font, PatternFill

from openpyxl.utils import get_column_letter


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
    worksheet.append(
        [
            _safe_text(meet.get("name")),
            _safe_text(meet.get("start_date")),
            *[_safe_text(event.get("label")) for event in events],
        ]
    )
    for cell in worksheet[1]:
        cell.fill = PatternFill("solid", fgColor="000000")
        cell.font = Font(color="FFFFFF", bold=True)
    gray_fill = PatternFill("solid", fgColor="D9D9D9")
    for swimmer in _people_by_last_name(list(payload.get("swimmers") or [])):
        participated = bool(swimmer.get("participated"))
        swimmer_id = int(swimmer["swimmer_id"])
        worksheet.append(
            [
                _safe_text(swimmer.get("name")),
                _safe_text(swimmer.get("age_group") or ""),
                *[
                    "X" if (swimmer_id, str(event["event_key"])) in entered else ""
                    for event in events
                ],
            ]
        )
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
    writer.writerow(
        [
            meet.get("name"),
            meet.get("start_date"),
            *[event.get("label") for event in events],
        ]
    )
    writer.writerow(["Swimmer", "Age group", *[event.get("label") for event in events]])
    for swimmer in _people_by_last_name(list(payload.get("swimmers") or [])):
        swimmer_id = int(swimmer["swimmer_id"])
        writer.writerow(
            [
                _safe_text(swimmer.get("name")),
                _safe_text(swimmer.get("age_group") or ""),
                *[
                    "X" if (swimmer_id, str(event["event_key"])) in entered else ""
                    for event in events
                ],
            ]
        )
    return stream.getvalue().encode("utf-8-sig")


from swimresults.shared.export_format import _people_by_last_name
from swimresults.shared.export_format import _safe_text
