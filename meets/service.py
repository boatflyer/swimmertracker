from __future__ import annotations

from datetime import date
from typing import Any, Mapping


MEET_STATUSES = ("draft", "open", "closed", "completed", "cancelled")
MEET_COURSES = ("Y", "M", "L")
ATTENDANCE_STATUSES = ("undecided", "attending", "not_attending")


def season_id_for_date(value: str) -> int | None:
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    start_year = parsed.year if parsed.month >= 9 else parsed.year - 1
    return start_year - 1996


def validate_meet_form(form: Mapping[str, Any], *, timestamp: str, actor: str) -> dict[str, Any]:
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
            raise ValueError("Choose a valid end date, or leave it blank for a one-day meet.") from exc
        if parsed_end < parsed_start:
            raise ValueError("The meet end date cannot be before its start date.")
    deadline = str(form.get("entry_deadline") or "").strip()
    if deadline:
        try:
            date.fromisoformat(deadline)
        except ValueError as exc:
            raise ValueError("Choose a valid entry deadline, or leave it blank.") from exc
    course = str(form.get("course") or "").strip().upper()
    if course and course not in MEET_COURSES:
        raise ValueError("Choose Short Course Yards, Short Course Meters, or Long Course Meters.")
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
