from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zipfile import BadZipFile, ZipFile
import xml.etree.ElementTree as ET


CANONICAL_HEADERS = {
    "age": ("age",),
    "birthday": ("birthday", "birthdate", "dob", "dateofbirth"),
    "gender": ("gender", "sex"),
    "id_card_number": (
        "idcard",
        "idcardnumber",
        "idcardno",
        "memberid",
        "usasid",
        "usaswimmingid",
    ),
    "first_name": ("membfirstname", "memberfirstname", "firstname", "first"),
    "last_name": ("memblastname", "memberlastname", "lastname", "last"),
    "roster": ("roster", "group", "traininggroup"),
}
REQUIRED_FIELDS = ("age", "birthday", "gender", "first_name", "last_name", "roster")
STRICT_IDENTITY_REQUIRED_FIELDS = (
    "birthday",
    "gender",
    "id_card_number",
    "first_name",
    "last_name",
)
NON_SWIMMER_ROSTERS = {"board", "coach", "coaches"}
XLSX_NS = {"a": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
REL_NS = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
OFFICE_REL_NS = {
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
}
MAX_ROSTER_ROWS = 10_000
MAX_XLSX_ARCHIVE_ENTRIES = 1_000
MAX_XLSX_UNCOMPRESSED_BYTES = 32 * 1024 * 1024
MAX_XLSX_COMPRESSION_RATIO = 250


@dataclass(frozen=True)
class RosterMember:
    age: int | None
    birthday: str
    gender: str
    id_card_number: str
    first_name: str
    last_name: str
    roster: str
    full_name: str
    is_swimmer: bool
    source_row: int


def parse_roster_file(
    path: str | Path,
    *,
    swimmers_only: bool = False,
    strict_identity: bool = False,
) -> list[RosterMember]:
    source = Path(path)
    suffix = source.suffix.lower()
    required_fields = (
        STRICT_IDENTITY_REQUIRED_FIELDS if strict_identity else REQUIRED_FIELDS
    )
    if suffix == ".xlsx":
        try:
            rows = _read_xlsx_rows(source, required_fields=required_fields)
        except (BadZipFile, ET.ParseError, KeyError, IndexError) as error:
            raise ValueError("Roster workbook is not a valid .xlsx file.") from error
    elif suffix == ".csv":
        rows = _read_csv_rows(source, required_fields=required_fields)
    else:
        raise ValueError(
            f"Unsupported roster file type '{source.suffix}'. Expected .xlsx or .csv."
        )

    members = [_member_from_row(row) for row in rows]
    if swimmers_only:
        members = [member for member in members if member.is_swimmer]
    if strict_identity:
        identity_members = members
        if swimmers_only:
            identity_members = [
                member
                for member in [_member_from_row(row) for row in rows]
                if member.roster.lower() not in NON_SWIMMER_ROSTERS
            ]
        incomplete = [
            member.source_row
            for member in identity_members
            if not member.first_name
            or not member.last_name
            or not member.birthday
            or member.gender not in {"F", "M"}
            or not member.id_card_number
        ]
        if incomplete:
            preview = ", ".join(str(row) for row in incomplete[:5])
            suffix = "" if len(incomplete) <= 5 else "…"
            raise ValueError(
                "Roster rows require First Name, Last Name, DOB, Gender, and USA Swimming ID "
                f"(incomplete rows: {preview}{suffix})."
            )
    return members


def write_roster_csv(members: list[RosterMember], path: str | Path) -> None:
    fieldnames = (
        list(asdict(members[0]).keys())
        if members
        else list(RosterMember.__dataclass_fields__.keys())
    )
    with Path(path).open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for member in members:
            writer.writerow(asdict(member))


def roster_summary(members: list[RosterMember]) -> dict[str, Any]:
    by_roster: dict[str, int] = {}
    swimmers = 0
    for member in members:
        by_roster[member.roster] = by_roster.get(member.roster, 0) + 1
        swimmers += int(member.is_swimmer)
    return {
        "rows": len(members),
        "swimmers": swimmers,
        "non_swimmers": len(members) - swimmers,
        "rosters": dict(sorted(by_roster.items())),
    }


def _read_csv_rows(
    path: Path,
    *,
    required_fields: tuple[str, ...] = REQUIRED_FIELDS,
) -> list[dict[str, Any]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            return []
        header_map = _header_map(reader.fieldnames, required_fields=required_fields)
        rows: list[dict[str, Any]] = []
        for index, row in enumerate(reader, start=2):
            if not any(str(value or "").strip() for value in row.values()):
                continue
            if len(rows) >= MAX_ROSTER_ROWS:
                raise ValueError(
                    f"Roster files are limited to {MAX_ROSTER_ROWS:,} data rows."
                )
            rows.append(
                _normalize_row(
                    {
                        field: row.get(header, "")
                        for field, header in header_map.items()
                    },
                    index,
                )
            )
        return rows


def _read_xlsx_rows(
    path: Path,
    *,
    required_fields: tuple[str, ...] = REQUIRED_FIELDS,
) -> list[dict[str, Any]]:
    with ZipFile(path) as workbook:
        _validate_xlsx_archive(workbook)
        shared_strings = _shared_strings(workbook)
        sheet_path = _first_sheet_path(workbook)
        sheet = ET.fromstring(workbook.read(sheet_path))
        matrix: list[tuple[int, list[Any]]] = []
        for row in sheet.findall(".//a:sheetData/a:row", XLSX_NS):
            if len(matrix) >= MAX_ROSTER_ROWS + 1:
                raise ValueError(
                    f"Roster files are limited to {MAX_ROSTER_ROWS:,} data rows."
                )
            values: list[Any] = []
            for cell in row.findall("a:c", XLSX_NS):
                column_index = _column_index(cell.attrib.get("r", ""))
                while len(values) < column_index:
                    values.append("")
                values.append(_cell_value(cell, shared_strings))
            matrix.append((int(row.attrib.get("r", len(matrix) + 1)), values))

    if not matrix:
        return []

    header_row_number, headers = next(
        (
            (row_number, values)
            for row_number, values in matrix
            if any(str(value or "").strip() for value in values)
        ),
        (1, []),
    )
    header_map = _header_map(
        [str(value or "") for value in headers],
        required_fields=required_fields,
    )
    parsed: list[dict[str, Any]] = []
    for row_number, values in matrix:
        if row_number <= header_row_number:
            continue
        if not any(str(value or "").strip() for value in values):
            continue
        by_header = {
            str(headers[index] or ""): values[index] if index < len(values) else ""
            for index in range(len(headers))
        }
        parsed.append(
            _normalize_row(
                {
                    field: by_header.get(header, "")
                    for field, header in header_map.items()
                },
                row_number,
            )
        )
    return parsed


def _validate_xlsx_archive(workbook: ZipFile) -> None:
    entries = workbook.infolist()
    if len(entries) > MAX_XLSX_ARCHIVE_ENTRIES:
        raise ValueError("Roster workbook contains too many archive entries.")
    total_size = 0
    for entry in entries:
        if entry.flag_bits & 0x1:
            raise ValueError("Encrypted roster workbooks are not supported.")
        total_size += int(entry.file_size)
        if total_size > MAX_XLSX_UNCOMPRESSED_BYTES:
            raise ValueError("Roster workbook expands beyond the 32 MB safety limit.")
        if entry.file_size >= 2 * 1024 * 1024:
            ratio = entry.file_size / max(1, entry.compress_size)
            if ratio > MAX_XLSX_COMPRESSION_RATIO:
                raise ValueError("Roster workbook has an unsafe compression ratio.")


def _member_from_row(row: dict[str, Any]) -> RosterMember:
    first_name = _clean_text(row.get("first_name"))
    last_name = _clean_text(row.get("last_name"))
    roster = _clean_text(row.get("roster"))
    gender = _clean_text(row.get("gender")).upper()
    age = _parse_int(row.get("age"))
    is_swimmer = bool(
        first_name
        and last_name
        and gender in {"F", "M"}
        and roster.lower() not in NON_SWIMMER_ROSTERS
    )
    return RosterMember(
        age=age,
        birthday=_format_birthday(row.get("birthday")),
        gender=gender,
        id_card_number=_clean_text(row.get("id_card_number")),
        first_name=first_name,
        last_name=last_name,
        roster=roster,
        full_name=" ".join(part for part in (first_name, last_name) if part),
        is_swimmer=is_swimmer,
        source_row=int(row.get("source_row") or 0),
    )


def _header_map(
    headers: list[str],
    *,
    required_fields: tuple[str, ...] = REQUIRED_FIELDS,
) -> dict[str, str]:
    normalized_to_original = {
        _normalize_header(header): header
        for header in headers
        if _normalize_header(header)
    }
    result: dict[str, str] = {}
    missing: list[str] = []
    for field, aliases in CANONICAL_HEADERS.items():
        match = next(
            (
                normalized_to_original[alias]
                for alias in aliases
                if alias in normalized_to_original
            ),
            None,
        )
        if match is None:
            if field in required_fields:
                missing.append(field)
            continue
        result[field] = match
    if missing:
        visible_headers = ", ".join(header for header in headers if str(header).strip())
        raise ValueError(
            f"Roster file is missing required columns: {', '.join(missing)}. Found: {visible_headers}"
        )
    return result


def _normalize_row(row: dict[str, Any], source_row: int) -> dict[str, Any]:
    normalized = dict(row)
    normalized["source_row"] = source_row
    return normalized


def _normalize_header(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _clean_text(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.endswith(".0") and text[:-2].isdigit():
        return text[:-2]
    return " ".join(text.split())


def _parse_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(float(str(value).strip()))
    except ValueError:
        return None


def _format_birthday(value: Any) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return ""
    for fmt in ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    if re.fullmatch(r"\d+(\.\d+)?", text):
        serial = float(text)
        if serial > 59:
            serial -= 1
        return (date(1899, 12, 31) + timedelta(days=int(serial))).isoformat()
    return text


def _shared_strings(workbook: ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in workbook.namelist():
        return []
    root = ET.fromstring(workbook.read("xl/sharedStrings.xml"))
    strings: list[str] = []
    for item in root.findall("a:si", XLSX_NS):
        strings.append(
            "".join(text.text or "" for text in item.findall(".//a:t", XLSX_NS))
        )
    return strings


def _first_sheet_path(workbook: ZipFile) -> str:
    workbook_root = ET.fromstring(workbook.read("xl/workbook.xml"))
    rel_id = workbook_root.find(".//a:sheets/a:sheet", {**XLSX_NS, **OFFICE_REL_NS})
    if rel_id is None:
        return "xl/worksheets/sheet1.xml"
    relationship_id = rel_id.attrib.get(
        "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    )
    if not relationship_id or "xl/_rels/workbook.xml.rels" not in workbook.namelist():
        return "xl/worksheets/sheet1.xml"
    rels = ET.fromstring(workbook.read("xl/_rels/workbook.xml.rels"))
    for rel in rels.findall("r:Relationship", REL_NS):
        if rel.attrib.get("Id") == relationship_id:
            target = rel.attrib.get("Target", "worksheets/sheet1.xml")
            return "xl/" + target.lstrip("/")
    return "xl/worksheets/sheet1.xml"


def _cell_value(cell: ET.Element, shared_strings: list[str]) -> Any:
    cell_type = cell.attrib.get("t")
    if cell_type == "inlineStr":
        return "".join(text.text or "" for text in cell.findall(".//a:t", XLSX_NS))
    value = cell.find("a:v", XLSX_NS)
    if value is None:
        return ""
    raw = value.text or ""
    if cell_type == "s":
        return (
            shared_strings[int(raw)]
            if raw.isdigit() and int(raw) < len(shared_strings)
            else ""
        )
    return raw


def _column_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    if not letters:
        return 0
    value = 0
    for letter in letters:
        value = (value * 26) + (ord(letter) - ord("A") + 1)
    return value - 1


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse an FMC-style roster .xlsx or .csv file."
    )
    parser.add_argument("path", type=Path, help="Roster .xlsx or same-format .csv file")
    parser.add_argument(
        "--swimmers-only",
        action="store_true",
        help="Exclude rows such as Coaches and Board",
    )
    parser.add_argument(
        "--format",
        choices=("summary", "json", "csv"),
        default="summary",
        help="Output format",
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON or CSV output to this file"
    )
    args = parser.parse_args()

    members = parse_roster_file(args.path, swimmers_only=args.swimmers_only)
    if args.format == "summary":
        payload: Any = roster_summary(members)
        text = json.dumps(payload, indent=2)
    elif args.format == "json":
        payload = [asdict(member) for member in members]
        text = json.dumps(payload, indent=2)
    else:
        if args.output is None:
            writer = csv.DictWriter(
                __import__("sys").stdout,
                fieldnames=list(RosterMember.__dataclass_fields__.keys()),
            )
            writer.writeheader()
            for member in members:
                writer.writerow(asdict(member))
            return
        write_roster_csv(members, args.output)
        return

    if args.output is not None:
        args.output.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


if __name__ == "__main__":
    main()
