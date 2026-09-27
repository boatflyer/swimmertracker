from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path
from types import MethodType
from typing import Any

from access_parser import AccessParser
from access_parser.parsing_primitives import parse_relative_object_metadata_struct
from access_parser.utils import parse_type

from swimresults.imports.models import ParsedMeet, ParsedResult, ParsedAthlete
from swimresults.imports.normalization import (
    COURSE_LETTER_TO_CODE,
    STROKE_LETTER_TO_INT,
    normalize_team_code,
    normalize_text,
    normalize_usaswimming_id,
)
from swimresults.shared.time_utils import event_age_label
from swimresults.shared.result_flags import DISQUALIFIED


REQUIRED_TABLE_COLUMNS = {
    "Meet": {"Meet_name1", "Meet_start", "Meet_end", "Meet_location"},
    "Team": {"Team_no", "Team_abbr"},
    "Athlete": {"Ath_no", "Team_no", "Last_name", "First_name", "Ath_Sex"},
    "Event": {"Event_ptr", "Event_dist", "Event_stroke", "Ind_rel"},
    "Entry": {"Event_ptr", "Ath_no"},
}
SELECTED_TABLE_COLUMNS = {
    "Meet": {"Meet_name1", "Meet_start", "Meet_end", "Meet_location"},
    "Team": {"Team_no", "Team_abbr"},
    "Athlete": {
        "Ath_no",
        "Team_no",
        "Last_name",
        "First_name",
        "Pref_name",
        "Initial",
        "Ath_Sex",
        "Ath_age",
        "Reg_no",
        "Birth_date",
    },
    "Event": {
        "Event_ptr",
        "Event_dist",
        "Event_stroke",
        "Ind_rel",
        "Low_age",
        "High_Age",
    },
    "Entry": {
        "Event_ptr",
        "Ath_no",
        "Pre_Time",
        "Pre_stat",
        "Pre_course",
        "Pre_dqcode",
        "Pre_place",
        "Sem_Time",
        "Sem_stat",
        "Sem_course",
        "Sem_dqcode",
        "Sem_place",
        "Fin_Time",
        "Fin_stat",
        "Fin_course",
        "Fin_dqcode",
        "Fin_place",
    },
}
ENTRY_COLUMNS = SELECTED_TABLE_COLUMNS["Entry"]
ROUND_FIELDS = (("Pre", "P"), ("Sem", "M"), ("Fin", "F"))
MAX_DATABASE_BYTES = 64 * 1024 * 1024
MAX_TABLE_ROWS = 100_000


def _table_rows(
    columns: dict[str, Any], *, selected: Iterable[str] | None = None
) -> list[dict[str, Any]]:
    names = [name for name in (selected or columns) if name in columns]
    row_count = max(
        (
            len(columns[name]) if isinstance(columns[name], list) else 0
            for name in names
        ),
        default=0,
    )
    if row_count > MAX_TABLE_ROWS:
        raise ValueError("Meet Manager table exceeds the row safety limit.")
    return [
        {
            name: columns[name][index]
            if isinstance(columns[name], list) and index < len(columns[name])
            else None
            for name in names
        }
        for index in range(row_count)
    ]


def _parse_selected_fixed(
    self: Any, record: bytes, column: Any, null_table: list[bool]
) -> None:
    if column.col_name_str not in self.selected_columns:
        return
    try:
        value = (
            (column.column_id < len(null_table) and null_table[column.column_id])
            if column.type == 1
            else parse_type(
                column.type,
                record[column.fixed_offset :],
                version=self.version,
            )
        )
    except Exception:
        value = None
    self.parsed_table[column.col_name_str].append(value)


def _parse_selected_dynamic(
    self: Any,
    original_record: bytes,
    metadata: Any,
    column_map: dict[int, Any],
    null_table: list[bool],
) -> None:
    offsets = metadata.variable_length_field_offsets
    jump = 0
    for index, column_index in enumerate(column_map):
        column = column_map[column_index]
        if self.version == 3 and index in metadata.variable_length_jump_table:
            jump += 0x100
        if column.col_name_str not in self.selected_columns:
            continue
        variable_index = int(column.variable_column_number)
        if variable_index >= len(offsets):
            self.parsed_table[column.col_name_str].append(None)
            continue
        start = offsets[variable_index]
        end = (
            metadata.var_len_count
            if variable_index + 1 == len(offsets)
            else offsets[variable_index + 1]
        )
        if start == end:
            self.parsed_table[column.col_name_str].append("")
            continue
        data = original_record[start + jump : end + jump]
        try:
            value = parse_type(column.type, data, len(data), version=self.version)
        except Exception:
            value = None
        self.parsed_table[column.col_name_str].append(value)


def _parse_meet_manager_dynamic_metadata(
    self: Any,
    reverse_record: bytes,
    original_record: bytes,
    null_table_length: int,
) -> Any:
    payload = reverse_record[null_table_length:]
    expected = self.table_header.variable_columns
    for start in range(min(12, len(payload))):
        try:
            metadata = parse_relative_object_metadata_struct(
                payload[start:], version=self.version
            )
        except Exception:
            continue
        if metadata.variable_length_field_count == expected:
            return metadata
    return None


def _parse_table(database: AccessParser, name: str) -> dict[str, Any]:
    table = database.get_table(name)
    if table is None:
        raise ValueError(f"Meet Manager database is missing the {name} table.")
    selected_columns = SELECTED_TABLE_COLUMNS[name]
    table.selected_columns = selected_columns
    table._parse_fixed_length_data = MethodType(_parse_selected_fixed, table)
    table._parse_dynamic_length_data = MethodType(_parse_selected_dynamic, table)
    table._parse_dynamic_length_records_metadata = MethodType(
        _parse_meet_manager_dynamic_metadata, table
    )
    parsed_table = table.parse()
    rows = _table_rows(parsed_table, selected=selected_columns)
    if name == "Entry":
        rows.sort(
            key=lambda row: (
                int(row.get("Ath_no") or 0),
                int(row.get("Event_ptr") or 0),
            )
        )
    return {
        name: [row.get(name) for row in rows]
        for name in selected_columns
        if name in parsed_table
    }


def _date_text(value: Any) -> str:
    text = str(value or "").strip()
    return text[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:[ T].*)?", text) else ""


def _positive_float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0.001 else None


def parse_meet_manager_file(
    path: Path,
) -> tuple[list[ParsedAthlete], ParsedMeet, list[ParsedResult]]:
    try:
        size = path.stat().st_size
    except OSError as error:
        raise ValueError("Meet Manager database could not be opened.") from error
    if size <= 0 or size > MAX_DATABASE_BYTES:
        raise ValueError("Meet Manager database exceeds the 64 MB safety limit.")
    try:
        database = AccessParser(path)
    except Exception as error:
        raise ValueError(
            "This is not a supported Meet Manager Access database."
        ) from error
    missing_tables = sorted(set(REQUIRED_TABLE_COLUMNS) - set(database.catalog))
    if missing_tables:
        raise ValueError(
            f"Meet Manager database is missing required tables: {', '.join(missing_tables)}."
        )

    try:
        raw_tables = {
            name: _parse_table(database, name) for name in REQUIRED_TABLE_COLUMNS
        }
    except ValueError:
        raise
    except Exception as error:
        raise ValueError("Meet Manager database could not be read.") from error
    for table_name, required_columns in REQUIRED_TABLE_COLUMNS.items():
        missing_columns = sorted(required_columns - set(raw_tables[table_name]))
        if missing_columns:
            raise ValueError(
                f"Meet Manager {table_name} table is missing required fields: {', '.join(missing_columns)}."
            )
    meet_rows = _table_rows(raw_tables["Meet"])
    if not meet_rows:
        raise ValueError("Meet Manager database does not contain meet information.")
    meet_row = meet_rows[0]
    team_rows = _table_rows(raw_tables["Team"])
    athlete_rows = _table_rows(raw_tables["Athlete"])
    event_rows = _table_rows(raw_tables["Event"])
    entry_rows = _table_rows(raw_tables["Entry"], selected=ENTRY_COLUMNS)

    teams = {
        int(row["Team_no"]): (
            "UN0"
            if normalize_team_code(str(row.get("Team_abbr") or ""))
            in {"UNAT", "UN0", "UN"}
            else normalize_team_code(str(row.get("Team_abbr") or ""))
        )
        for row in team_rows
        if row.get("Team_no") is not None
    }
    swimmers: list[ParsedAthlete] = []
    swimmers_by_number: dict[int, ParsedAthlete] = {}
    source_file = str(path.resolve())
    for index, row in enumerate(athlete_rows, start=1):
        if row.get("Ath_no") is None:
            continue
        athlete_number = int(row["Ath_no"])
        swimmer = ParsedAthlete(
            source_file=source_file,
            line_number=index,
            gender=normalize_text(str(row.get("Ath_Sex") or "")),
            source_member_number=str(athlete_number),
            last_name=normalize_text(str(row.get("Last_name") or "")),
            first_name=normalize_text(str(row.get("First_name") or "")),
            preferred_name=normalize_text(str(row.get("Pref_name") or "")),
            middle_initial=normalize_text(str(row.get("Initial") or "")),
            age=int(row["Ath_age"]) if row.get("Ath_age") is not None else None,
            usaswimming_id=normalize_usaswimming_id(str(row.get("Reg_no") or "")),
            dob=_date_text(row.get("Birth_date")) or None,
            team_code=teams.get(int(row["Team_no"]), "")
            if row.get("Team_no") is not None
            else "",
            raw_record="",
        )
        swimmers.append(swimmer)
        swimmers_by_number[athlete_number] = swimmer

    events = {
        int(row["Event_ptr"]): row
        for row in event_rows
        if row.get("Event_ptr") is not None
        and row.get("Ind_rel") == "I"
        and row.get("Event_stroke") in STROKE_LETTER_TO_INT
    }
    results: list[ParsedResult] = []
    for entry in entry_rows:
        athlete_number = entry.get("Ath_no")
        event_pointer = entry.get("Event_ptr")
        if athlete_number is None or event_pointer is None:
            continue
        swimmer = swimmers_by_number.get(int(athlete_number))
        event = events.get(int(event_pointer))
        if swimmer is None or event is None:
            continue
        try:
            distance = int(float(event.get("Event_dist")))
        except (TypeError, ValueError):
            continue
        if distance <= 0:
            continue
        for prefix, round_letter in ROUND_FIELDS:
            time_seconds = _positive_float(entry.get(f"{prefix}_Time"))
            course_letter = normalize_text(
                str(entry.get(f"{prefix}_course") or "")
            ).upper()
            dq_code = normalize_text(str(entry.get(f"{prefix}_dqcode") or ""))
            status = normalize_text(str(entry.get(f"{prefix}_stat") or "")).upper()
            place = entry.get(f"{prefix}_place")
            if (
                time_seconds is None
                or course_letter not in COURSE_LETTER_TO_CODE
            ):
                continue
            disqualified = bool(dq_code or status in {"F", "Q"} or place == 0)
            results.append(
                ParsedResult(
                    member_number=str(athlete_number),
                    team_code=swimmer.team_code,
                    distance=distance,
                    stroke_letter=str(event["Event_stroke"]),
                    course=COURSE_LETTER_TO_CODE[course_letter],
                    round_letter=round_letter,
                    time_seconds=time_seconds,
                    swimmer_age=swimmer.age,
                    event_age=event_age_label(
                        int(event["Low_age"])
                        if event.get("Low_age") is not None
                        else None,
                        int(event["High_Age"])
                        if event.get("High_Age") is not None
                        else None,
                    ),
                    gender=swimmer.gender,
                    flags=(DISQUALIFIED,) if disqualified else (),
                )
            )

    result_courses = {result.course for result in results}
    meet = ParsedMeet(
        name=normalize_text(str(meet_row.get("Meet_name1") or "")),
        venue=normalize_text(str(meet_row.get("Meet_location") or "")),
        start_date=_date_text(meet_row.get("Meet_start")),
        end_date=_date_text(meet_row.get("Meet_end")),
        canonical_course=next(iter(result_courses))
        if len(result_courses) == 1
        else None,
    )
    return swimmers, meet, results


def meet_manager_version_from_filename(path: Path) -> str | None:
    match = re.search(r"(?:^|-)mm([6-8])(?:-|\.)", path.name.lower())
    return f"Meet Manager {match.group(1)}" if match else None
