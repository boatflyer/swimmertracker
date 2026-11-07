from __future__ import annotations

from datetime import date
import sqlite3
from typing import Any, Mapping

from swimresults.shared.time_utils import age_on_date, age_matches_group, coach_age_band_for_age
from swimresults.shared.season import meet_course_type_for_date, meet_season_id_for_date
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
    roster = list_meet_entry_swimmers(
        connection, season_id=meet["season_id"],
        course_type=meet_course_type_for_date(meet_date), gender=gender, allowed_age_group=allowed_age_group,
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
    coach_entries = list_planned_meet_entries(connection, planned_meet_id, swimmer_ids=swimmer_ids)
    linked_results = list_linked_meet_participation(connection, planned_meet_id, swimmer_ids=swimmer_ids)
    entered_ids = {int(row["swimmer_id"]) for row in coach_entries}
    participated_ids = {int(row["swimmer_id"]) for row in linked_results}
    for swimmer in roster:
        swimmer_id = int(swimmer["swimmer_id"])
        swimmer["has_entries"] = int(swimmer_id in entered_ids)
        # The legacy field includes any linked result, even one without an editable event.
        swimmer["has_individual_result"] = int(swimmer_id in participated_ids)
        swimmer["participated"] = swimmer_id in entered_ids or swimmer_id in participated_ids
    roster.sort(key=lambda swimmer: person_name_sort_key(swimmer.get("name")))
    allowed_swimmer_ids = {int(swimmer["swimmer_id"]) for swimmer in roster}
    allowed_event_keys = {str(event["event_key"]) for event in catalog}
    entries = [
        {"swimmer_id": swimmer_id, "event_key": event_key}
        for swimmer_id, event_key in sorted(
            {
                (int(row["swimmer_id"]), str(row["event_key"]))
                for row in (
                    *coach_entries,
                    *linked_results,
                )
                if str(row["event_key"]) in allowed_event_keys and int(row["swimmer_id"]) in allowed_swimmer_ids
            }
        )
    ]
    return {
        "meet": meet,
        "course": course,
        "events": catalog,
        "swimmers": roster,
        "entries": entries,
        "edit_error": "Choose a course for this meet before editing entries."
        if not course
        else "",
    }


def save_meet_entries(
    connection: sqlite3.Connection,
    sheet: Mapping[str, Any],
    entries: list[dict[str, Any]],
    *,
    updated_at: str,
    actor: str,
) -> int:
    planned_meet_id = int(sheet["meet"]["planned_meet_id"])
    if not sheet["course"]:
        raise ValueError("Choose a course for this meet before editing entries.")
    event_keys = {str(row["event_key"]) for row in sheet["events"]}
    allowed_swimmer_ids = {int(row["swimmer_id"]) for row in sheet["swimmers"]}
    validated: list[tuple[int, str]] = []
    for entry in entries:
        swimmer_id = entry.get("swimmer_id")
        event_key = str(entry.get("event_key") or "")
        if not isinstance(swimmer_id, int) or swimmer_id not in allowed_swimmer_ids:
            raise ValueError(
                "Entries can only be saved for swimmers on the club roster."
            )
        if event_key not in event_keys:
            raise ValueError("Entries can only use events selected for this meet.")
        validated.append((swimmer_id, event_key))
    unique_entries = list(dict.fromkeys(validated))
    replace_planned_meet_entries(
        connection,
        planned_meet_id,
        unique_entries,
        updated_at=updated_at,
        actor=actor,
        visible_swimmer_ids=allowed_swimmer_ids,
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
