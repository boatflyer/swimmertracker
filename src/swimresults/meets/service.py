from __future__ import annotations

from datetime import date
import sqlite3
from typing import Any, Mapping

from swimresults.shared.time_utils import age_on_date, age_matches_group, coach_age_band_for_age
from swimresults.shared.season import course_code, course_label, meet_course_season, meet_season_id_for_date
from swimresults.shared.name_utils import person_name_sort_key
from swimresults.results.standards.service import individual_event_catalog

from swimresults.meets.repository import (
    fetch_planned_meet,
    list_planned_meets,
    list_meet_entry_swimmers,
    list_planned_meet_entries,
    list_linked_meet_participation,
    replace_planned_meet_entries,
)


MEET_STATUSES = ("draft", "open", "closed", "completed", "cancelled")
MEET_COURSES = ("Y", "S", "L")
MEET_STANDARDS_COURSES = {"Y": "SCY", "M": "SCM", "S": "SCM", "L": "LCM"}


def list_meet_choices(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    meets = sorted(
        list_planned_meets(connection), key=lambda meet: str(meet["name"]).casefold()
    )
    return sorted(meets, key=lambda meet: str(meet.get("start_date") or ""), reverse=True)


def season_id_for_date(value: str) -> int | None:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return meet_season_id_for_date(parsed)


def validate_meet_form(
    form: Mapping[str, Any], *, timestamp: str, actor: str
) -> dict[str, Any]:
    name = str(form.get("name") or "").strip()
    start_date = str(form.get("start_date") or "").strip()
    end_date = str(form.get("end_date") or "").strip()
    if not name:
        raise ValueError("Enter a meet name so coaches can recognize it later.")
    if len(name) > 160:
        raise ValueError("Meet names must be 160 characters or fewer.")
    try:
        parsed_start = date.fromisoformat(start_date)
    except ValueError as exc:
        raise ValueError("Choose a valid start date for the meet.") from exc
    if end_date:
        try:
            parsed_end = date.fromisoformat(end_date)
        except ValueError as exc:
            raise ValueError(
                "Choose a valid end date, or leave it blank for a one-day meet."
            ) from exc
        if parsed_end < parsed_start:
            raise ValueError("The meet end date cannot be before its start date.")
    deadline = str(form.get("entry_deadline") or "").strip()
    if deadline:
        try:
            date.fromisoformat(deadline)
        except ValueError as exc:
            raise ValueError(
                "Choose a valid entry deadline, or leave it blank."
            ) from exc
    course = str(form.get("course") or "").strip().upper()
    if course == "M":
        course = "S"
    if course and course not in MEET_COURSES:
        raise ValueError(
            "Choose Short Course Yards, Short Course Meters, or Long Course Meters."
        )
    status = str(form.get("status") or "draft").strip().lower()
    if status not in MEET_STATUSES:
        raise ValueError("Choose a valid meet status.")
    return {
        "name": name,
        "start_date": start_date,
        "end_date": end_date or None,
        "venue": str(form.get("venue") or "").strip()[:200] or None,
        "course": course or None,
        "entry_deadline": deadline or None,
        "notes": str(form.get("notes") or "").strip()[:2000] or None,
        "status": status,
        "season_id": season_id_for_date(start_date),
        "created_at": timestamp,
        "created_by": actor,
        "updated_at": timestamp,
    }


def entry_meet_context(connection: sqlite3.Connection, planned_meet_id: int) -> dict[str, Any] | None:
    meet = fetch_planned_meet(connection, planned_meet_id)
    if not meet:
        return None
    roster = meet_course_season(date.fromisoformat(meet["start_date"]))
    pool = course_code(meet["course"])
    return {
        "planned_meet_id": planned_meet_id,
        "name": meet["name"],
        "linked": bool(meet["imported_meet_count"]),
        "cancelled": meet["status"] == "cancelled",
        "available": roster.is_available(date.today()),
        "roster": roster.course_type,
        "season": {
            "id": f"{roster.season_id}:{pool}",
            "season_id": roster.season_id,
            "course": pool,
            "label": f"{roster.label} · {course_label(pool)}",
        },
    }


def build_meet_entry_sheet(
    connection: sqlite3.Connection, planned_meet_id: int, *,
    gender: str = "", age_groups: tuple[str, ...] = (), allowed_age_group: str = "",
) -> dict[str, Any] | None:
    meet = fetch_planned_meet(connection, planned_meet_id)
    if meet is None:
        return None
    course = MEET_STANDARDS_COURSES.get(str(meet.get("course") or ""), "")
    catalog = individual_event_catalog(course) if course else []
    meet_date = date.fromisoformat(str(meet["start_date"]))
    calendar = meet_course_season(meet_date)
    roster = list_meet_entry_swimmers(
        connection, season_id=meet["season_id"],
        course_type=calendar.course_type, gender=gender, allowed_age_group=allowed_age_group,
    )
    for swimmer in roster:
        age = age_on_date(swimmer.get("birth_date"), meet_date)
        if age is None:
            age = swimmer.get("swimmer_age")
        swimmer["swimmer_age"] = age
        swimmer["age_group"] = (
            coach_age_band_for_age(int(age)) if age is not None else "Unknown age"
        )
        swimmer.pop("birth_date", None)
        swimmer["planned_meet_id"] = planned_meet_id
    if age_groups:
        roster = [swimmer for swimmer in roster if any(
            age_matches_group(swimmer["swimmer_age"], group) for group in age_groups
        )]
    swimmer_ids = tuple(int(swimmer["swimmer_id"]) for swimmer in roster)
    linked = bool(meet["imported_meet_count"])
    load_entries = list_linked_meet_participation if linked else list_planned_meet_entries
    rows = load_entries(connection, planned_meet_id, swimmer_ids=swimmer_ids)
    allowed_event_keys = {event["event_key"] for event in catalog}
    pairs = {
        (int(row["swimmer_id"]), row["event_key"])
        for row in rows if row["event_key"] in allowed_event_keys
    }
    entered_ids = {swimmer_id for swimmer_id, _ in pairs}
    participated_ids = {int(row["swimmer_id"]) for row in rows} if linked else entered_ids
    for swimmer in roster:
        swimmer_id = int(swimmer["swimmer_id"])
        swimmer["has_entries"] = int(swimmer_id in entered_ids)
        # The legacy field includes any linked result, even one without an individual event.
        swimmer["has_individual_result"] = int(linked and swimmer_id in participated_ids)
        swimmer["participated"] = swimmer_id in participated_ids
    roster.sort(key=lambda swimmer: person_name_sort_key(swimmer.get("name")))
    entries = [
        {"swimmer_id": swimmer_id, "event_key": event_key}
        for swimmer_id, event_key in sorted(pairs)
    ]
    meet["entry_count"] = len(entries)
    meet["entered_swimmer_count"] = len(entered_ids)
    edit_error = ""
    if meet["status"] == "cancelled":
        edit_error = "Cancelled meets cannot be edited."
    elif not calendar.is_available(date.today()):
        edit_error = "This course season is not available yet."
    elif not course:
        edit_error = "Choose a course for this meet before editing entries."
    elif linked:
        edit_error = "Entries are read-only because results are linked to this meet."
    return {
        "meet": meet,
        "course": course,
        "events": catalog,
        "swimmers": roster,
        "entries": entries,
        "edit_error": edit_error,
    }


def save_meet_entries(
    connection: sqlite3.Connection,
    sheet: Mapping[str, Any],
    entries: list[dict[str, Any]],
    *,
    updated_at: str,
    actor: str,
    changed_only: bool = False,
) -> int:
    planned_meet_id = int(sheet["meet"]["planned_meet_id"])
    if sheet.get("edit_error"):
        raise ValueError(sheet["edit_error"])
    event_keys = {str(row["event_key"]) for row in sheet["events"]}
    allowed_swimmer_ids = {int(row["swimmer_id"]) for row in sheet["swimmers"]}
    validated: dict[tuple[int, str], bool] = {}
    for entry in entries:
        swimmer_id = entry.get("swimmer_id")
        event_key = str(entry.get("event_key") or "")
        if not isinstance(swimmer_id, int) or swimmer_id not in allowed_swimmer_ids:
            raise ValueError(
                "Entries can only be saved for swimmers on the club roster."
            )
        if event_key not in event_keys:
            raise ValueError("Entries can only use events selected for this meet.")
        validated[swimmer_id, event_key] = entry["entered"] if changed_only else True
    unique_entries = [pair for pair, entered in validated.items() if entered]
    replace_planned_meet_entries(
        connection,
        planned_meet_id,
        unique_entries,
        updated_at=updated_at,
        actor=actor,
        visible_swimmer_ids=allowed_swimmer_ids,
        changed_cells=tuple(validated) if changed_only else None,
    )
    return len(unique_entries)


def delete_planned_meet(
    connection: sqlite3.Connection, planned_meet_id: int
) -> dict[str, int]:
    from swimresults.platform.transactions import transaction
    from swimresults.meets.repository import delete_meet_rows, meet_deletion_summary

    with transaction(connection):
        summary = meet_deletion_summary(connection, planned_meet_id)
        delete_meet_rows(connection, planned_meet_id)
    return summary
