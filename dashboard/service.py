from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any, Callable

from shared.season import (
    course_type_for_date,
    dashboard_season_id_for_date,
    meet_season_id_for_date,
    roster_season_label,
)


def _date_label(value: str | None) -> str:
    if not value:
        return "Date not set"
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return value
    return f"{parsed:%a, %b} {parsed.day}"


def _prepare_meets(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    prepared: list[dict[str, Any]] = []
    for raw_meet in rows:
        meet = dict(raw_meet)
        meet["date_label"] = _date_label(str(meet.get("start_date") or ""))
        prepared.append(meet)
    return prepared


def build_dashboard_summary(
    connection: Any,
    *,
    club_slug: str,
    fetch_snapshot_fn: Callable[..., dict[str, Any]],
    current_time: datetime | None = None,
    can_upload: bool = True,
    can_manage_meets: bool = True,
    is_admin_or_owner: bool = False,
) -> dict[str, Any]:
    timestamp = current_time or datetime.now(UTC)
    dashboard_season_id = dashboard_season_id_for_date(timestamp.date())
    dashboard_course_type = course_type_for_date(timestamp.date())
    meet_season_id = meet_season_id_for_date(timestamp.date())
    snapshot = fetch_snapshot_fn(
        connection,
        club_slug=club_slug,
        today=timestamp.date().isoformat(),
        now=timestamp.isoformat(),
        dashboard_season_id=dashboard_season_id,
        dashboard_course_type=dashboard_course_type,
        meet_season_id=meet_season_id,
    )
    counts = {key: int(value or 0) for key, value in snapshot.get("counts", {}).items()}

    upcoming_meets = _prepare_meets(snapshot.get("upcoming_meets", []))
    past_meets = _prepare_meets(snapshot.get("past_meets", []))

    results_due = next(
        (meet for meet in past_meets if not int(meet.get("imported_meet_count") or 0)),
        None,
    )
    next_without_entries = next(
        (meet for meet in upcoming_meets if not int(meet.get("entry_count") or 0)),
        None,
    )
    missing_identity = (snapshot.get("missing_identity") or [None])[0]
    reminder = None
    if can_upload and results_due:
        reminder = {
            "kind": "results_due",
            "title": "Add missing meet results",
            "text": f"{results_due['name']} has passed without linked results.",
            "meet": results_due,
        }
    elif can_manage_meets and next_without_entries:
        reminder = {
            "kind": "entries_due",
            "title": "Mark meet entries",
            "text": f"{next_without_entries['name']} has no marked entries yet.",
            "meet": next_without_entries,
        }
    elif missing_identity:
        reminder = {
            "kind": "identity_due",
            "title": "Complete swimmer identity",
            "text": f"{missing_identity.get('name') or 'An active swimmer'} is missing required identity details.",
            "swimmer": missing_identity,
        }
    elif is_admin_or_owner and int(counts.get("pending_coach_count") or 0):
        reminder = {
            "kind": "coach_due",
            "title": "Approve a coach account",
            "text": "A verified coach is waiting for approval.",
        }

    configured = snapshot.get("current_roster")
    default_course = "Y" if dashboard_course_type == "short" else "L"
    return {
        "counts": counts,
        "active_swimmer_count": int(snapshot.get("active_swimmer_count") or 0),
        "season_id": dashboard_season_id,
        "season_label": roster_season_label(dashboard_season_id, dashboard_course_type),
        "course_type": dashboard_course_type,
        "default_course": default_course,
        "configured": configured is not None,
        "setup_required": configured is None,
        "reminder": reminder,
        "upcoming_meets": upcoming_meets,
        "next_meet": upcoming_meets[0] if upcoming_meets else None,
        "past_meets": past_meets,
        "results_due": results_due,
    }
