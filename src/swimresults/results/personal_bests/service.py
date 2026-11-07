from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from swimresults.shared.athlete_scope import roster_scope_allows
from swimresults.shared.commands import CommandError
from swimresults.shared.season import course_code, is_course_season_available
from swimresults.shared.time_utils import (
    format_swim_time_seconds,
    parse_swim_time_text,
    standards_event_components,
)
from swimresults.results.personal_bests.repository import (
    fetch_swimmer_for_manual_best,
    upsert_manual_result,
)


def save_manual_personal_best(
    connection: Any,
    access: Any,
    payload: dict[str, Any],
    *,
    actor: str,
    timestamp: str | None = None,
) -> dict[str, Any]:
    allowed_fields = {"season_id", "course", "swimmer_id", "event", "time_text"}
    if set(payload) != allowed_fields:
        raise CommandError("invalid_manual_pb", "Provide season, course, swimmer, event, and time.")
    if access.role not in {"coach", "admin"} or access.parent_permissions:
        raise CommandError("forbidden", "Only coaches can edit personal bests.", 403)
    try:
        selected_season_id = int(payload["season_id"])
        swimmer_id = int(payload["swimmer_id"])
    except (TypeError, ValueError) as error:
        raise CommandError("invalid_manual_pb", "Choose a valid season and swimmer.") from error
    selected_course = course_code(str(payload["course"]))
    if selected_course is None or not is_course_season_available(
        selected_season_id, selected_course
    ):
        raise CommandError("invalid_manual_pb", "Choose an available course season.")
    event = standards_event_components(str(payload["event"]))
    if event is None:
        raise CommandError("invalid_manual_pb", "Choose a valid individual event.")
    seconds = parse_swim_time_text(str(payload["time_text"]))
    if seconds is None:
        raise CommandError("invalid_manual_pb", "Enter a positive time such as 29.51 or 1:02.34.")
    course_type = "long" if selected_course == "L" else "short"
    swimmer = fetch_swimmer_for_manual_best(
        connection,
        swimmer_id,
        season_id=selected_season_id,
        course_type=course_type,
    )
    if swimmer is None or not roster_scope_allows(
        swimmer,
        access.coach_scope,
        fallback_age=swimmer.get("swimmer_age") if swimmer else None,
    ):
        raise CommandError("not_found", "Swimmer not found in the selected roster.", 404)
    effective_season_id = selected_season_id - 1
    distance, stroke = event
    formatted = format_swim_time_seconds(seconds)
    now = timestamp or datetime.now(UTC).isoformat()
    upsert_manual_result(
        connection,
        swimmer_id=swimmer_id,
        season_id=effective_season_id,
        event_course=selected_course,
        event_distance=distance,
        event_stroke=stroke,
        time_text=formatted,
        time_seconds=seconds,
        timestamp=now,
        actor=actor,
    )
    return {
        "swimmer_id": swimmer_id,
        "season_id": effective_season_id,
        "course": selected_course,
        "event": str(payload["event"]),
        "time_text": formatted,
        "time_seconds": seconds,
        "is_manual_pb": True,
    }


def save_manual_personal_bests(
    connection: Any,
    access: Any,
    payload: dict[str, Any],
    *,
    actor: str,
    timestamp: str | None = None,
) -> dict[str, Any]:
    if set(payload) != {"season_id", "course", "updates"}:
        raise CommandError(
            "invalid_manual_pb",
            "Provide season, course, and the previous-best updates.",
        )
    updates = payload.get("updates")
    if not isinstance(updates, list) or not 1 <= len(updates) <= 1000:
        raise CommandError(
            "invalid_manual_pb",
            "Provide between 1 and 1000 previous-best updates.",
        )
    saved: list[dict[str, Any]] = []
    for update in updates:
        if not isinstance(update, dict) or set(update) != {
            "swimmer_id",
            "event",
            "time_text",
        }:
            raise CommandError(
                "invalid_manual_pb",
                "Each update needs a swimmer, event, and time.",
            )
        saved.append(
            save_manual_personal_best(
                connection,
                access,
                {
                    "season_id": payload["season_id"],
                    "course": payload["course"],
                    **update,
                },
                actor=actor,
                timestamp=timestamp,
            )
        )
    return {"updates": saved, "updated_count": len(saved)}
