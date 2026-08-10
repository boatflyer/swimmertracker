"""Per-swimmer / per-event / per-course analysis data.

Builds a payload that the front-end charting layer renders:
- All swims for (swimmer, event, course), sorted by date, with PB flags.
- National standards (B/BB/A/AA/AAA/AAAA) for the swimmer's *current* age
  group as horizontal overlay lines.
- Illinois Regional + Age Group cuts for the swimmer's *current* age, if
  applicable (only ages 9-14 today).
- Age-up boundaries (where the swimmer's `age_group` changed) to render
  as vertical guides; cross-age comparisons usually deserve context.
- Per-(event, course) catalog of everything the swimmer has ever swum
  so the UI can show a picker.

Only descriptive analytics — no prediction. The front end may overlay a
user-set goal time, but the server does not infer one.
"""

from __future__ import annotations

import logging
import sqlite3
from typing import Any, Callable

from shared.championship_calendar import (
    AgeGroupContext,
    contexts_for_age_groups,
    group_metadata,
    standards_age_for_contexts,
)
from shared.constants import AGE_GROUPS
from shared.roster_scope import active_swimmer_filter_sql
from shared.time_utils import (
    age_group_for_age,
    illinois_age_label,
    standards_gender,
)
from standards.loader import load_illinois_standards, load_national_standards


logger = logging.getLogger(__name__)


# event_course (DB) → canonical course code used everywhere else.
_COURSE_CANONICAL = {"Y": "Y", "M": "S", "S": "S", "L": "L"}
_COURSE_LABELS = {"Y": "SCY", "M": "SCM", "S": "SCM", "L": "LCM"}


def _canonical_course(raw: str | None) -> str | None:
    if raw is None:
        return None
    return _COURSE_CANONICAL.get(str(raw).strip().upper())


def _format_time_text(seconds: float) -> str:
    if seconds is None:
        return ""
    if seconds >= 60:
        minutes = int(seconds) // 60
        remainder = seconds - minutes * 60
        return f"{minutes}:{remainder:05.2f}"
    return f"{seconds:.2f}"


def _fetch_swimmer(connection: sqlite3.Connection, swimmer_id: int) -> dict[str, Any] | None:
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    row = connection.execute(
        f"""
        SELECT s.swimmer_id, s.name, s.gender, s.swimmer_age,
               p.birth_date AS _birth_date
        FROM swimmers s
        LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
        WHERE s.swimmer_id = ? AND {active_sql}
        """,
        (swimmer_id, *active_params),
    ).fetchone()
    return dict(row) if row else None


def _fetch_event_catalog(connection: sqlite3.Connection, swimmer_id: int) -> list[dict[str, Any]]:
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    rows = connection.execute(
        f"""
        SELECT event_name, event_course, COUNT(*) AS swim_count, MAX(time_seconds) AS slowest, MIN(time_seconds) AS pb
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        WHERE r.swimmer_id = ? AND {active_sql}
          AND event_name IS NOT NULL AND event_name != ''
        GROUP BY r.event_name, r.event_course
        ORDER BY r.event_name, r.event_course
        """,
        (swimmer_id, *active_params),
    ).fetchall()
    catalog: list[dict[str, Any]] = []
    for row in rows:
        course = _canonical_course(row["event_course"])
        if course is None:
            continue
        catalog.append(
            {
                "event_name": row["event_name"],
                "course": course,
                "course_label": _COURSE_LABELS.get(course, course),
                "swim_count": int(row["swim_count"] or 0),
                "pb_seconds": float(row["pb"]) if row["pb"] is not None else None,
            }
        )
    return catalog


def _fetch_event_swims(
    connection: sqlite3.Connection,
    swimmer_id: int,
    event_name: str,
    course_aliases: tuple[str, ...],
) -> list[dict[str, Any]]:
    placeholders = ",".join("?" * len(course_aliases))
    active_sql, active_params = active_swimmer_filter_sql(connection, "s.swimmer_id")
    rows = connection.execute(
        f"""
        SELECT
            r.meet_id,
            r.season_id,
            r.swimmer_age AS at_swim_age,
            r.event_name,
            r.event_course,
            r.event_distance,
            r.event_stroke,
            r.round_name,
            r.time_text,
            r.time_seconds,
            r.place_text,
            r.flags,
            m.meet_name,
            m.meet_date
        FROM results r
        JOIN swimmers s ON s.swimmer_id = r.swimmer_id
        LEFT JOIN swimmer_meets m
          ON m.swimmer_id = r.swimmer_id AND m.meet_id = r.meet_id
        WHERE r.swimmer_id = ?
          AND r.event_name = ?
          AND r.event_course IN ({placeholders})
          AND r.time_seconds IS NOT NULL
          AND r.time_seconds > 0
          AND {active_sql}
        ORDER BY
            COALESCE(m.meet_date, ''),
            m.meet_id,
            CASE r.round_name
                WHEN 'Prelims' THEN 0
                WHEN 'Swim-off' THEN 1
                WHEN 'Finals' THEN 2
                ELSE 3
            END,
            r.time_seconds
        """,
        (swimmer_id, event_name, *course_aliases, *active_params),
    ).fetchall()
    return [dict(row) for row in rows]


def _annotate_pbs(swims: list[dict[str, Any]]) -> None:
    """Mark cumulative personal-best swims (best time achieved up to and
    including this swim, walking forward through the chronological list)."""
    best_so_far: float | None = None
    for swim in swims:
        seconds = swim.get("time_seconds")
        is_pb = False
        if seconds is not None and (best_so_far is None or seconds < best_so_far):
            best_so_far = float(seconds)
            is_pb = True
        swim["is_pb"] = is_pb


def _age_up_markers(swims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Find places where the swimmer's age_group label changed between
    consecutive swims (chronologically). Returns one marker per change,
    pointing at the first swim of the new age_group."""
    markers: list[dict[str, Any]] = []
    previous_group: str | None = None
    for swim in swims:
        group = swim.get("age_group")
        if group and group != previous_group:
            if previous_group is not None:
                markers.append(
                    {
                        "from_age_group": previous_group,
                        "to_age_group": group,
                        "meet_date": swim.get("meet_date"),
                        "meet_name": swim.get("meet_name"),
                    }
                )
            previous_group = group
    return markers


def _national_standards_for(
    age_group: str | None,
    gender: str,
    event_name: str,
    course_label: str,
) -> list[dict[str, Any]]:
    if not age_group:
        return []
    gender_value = standards_gender(gender)
    if gender_value is None:
        return []
    rows = load_national_standards().get((age_group, gender_value, event_name, course_label), [])
    return [
        {
            "label": str(row["label"]),
            "seconds": float(row["seconds"]),
            "time": str(row["time"]),
        }
        for row in rows
    ]


def _illinois_cuts_for(
    swimmer_age: int | None,
    gender: str,
    event_name: str,
    course_label: str,
) -> dict[str, Any]:
    label = illinois_age_label(swimmer_age)
    gender_value = standards_gender(gender)
    if not label or gender_value is None:
        return {"regional": None, "age_group": None, "senior": [], "illinois_age_label": label}
    lookup = load_illinois_standards()
    if label == "15-18":
        senior_levels = (
            ("winter_senior_regional", "Winter Regionals", "cutoff-regional"),
            ("winter_senior_champs", "Winter Championships", "cutoff-age-group"),
            ("summer_senior_regional", "Summer Regionals", "cutoff-regional"),
            ("summer_senior_champs", "Summer Championships", "cutoff-age-group"),
        )
        return {
            "illinois_age_label": label,
            "regional": None,
            "age_group": None,
            "senior": [
                {
                    "meet_level": meet_level,
                    "label": level_label,
                    "css_class": css_class,
                    "seconds": float(cut["seconds"]),
                    "time": str(cut["time"]),
                }
                for meet_level, level_label, css_class in senior_levels
                if (cut := lookup.get((label, gender_value, event_name, course_label, meet_level)))
            ],
        }
    regional = lookup.get((label, gender_value, event_name, course_label, "regional"))
    age_group_cut = lookup.get((label, gender_value, event_name, course_label, "age_group_champs"))
    return {
        "illinois_age_label": label,
        "regional": (
            {"seconds": float(regional["seconds"]), "time": str(regional["time"])}
            if regional
            else None
        ),
        "age_group": (
            {"seconds": float(age_group_cut["seconds"]), "time": str(age_group_cut["time"])}
            if age_group_cut
            else None
        ),
        "senior": [],
    }


def build_swimmer_analysis(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    event_name: str = "",
    course: str = "",
    age_group_for_age_fn: Callable[[int | None], str | None] = age_group_for_age,
    age_contexts: tuple[AgeGroupContext, ...] = (),
) -> dict[str, Any] | None:
    swimmer = _fetch_swimmer(connection, swimmer_id)
    if swimmer is None:
        return None

    display_contexts = age_contexts or contexts_for_age_groups(AGE_GROUPS)
    swimmer_metadata = group_metadata(
        swimmer.get("_birth_date"),
        swimmer.get("swimmer_age"),
        display_contexts,
    )
    current_age = standards_age_for_contexts(
        swimmer.get("_birth_date"),
        swimmer.get("swimmer_age"),
        display_contexts,
    )
    catalog = _fetch_event_catalog(connection, swimmer_id)
    if not catalog:
        payload = {
            "swimmer": {
                "swimmer_id": swimmer["swimmer_id"],
                "name": swimmer["name"],
                "gender": swimmer["gender"],
                "swimmer_age": swimmer.get("swimmer_age"),
                "age_group": age_group_for_age_fn(current_age),
            },
            "available_events": [],
            "selection": None,
            "swims": [],
            "national_standards": [],
            "illinois_cuts": {"illinois_age_label": None, "regional": None, "age_group": None, "senior": []},
            "age_up_markers": [],
        }
        if age_contexts:
            payload["swimmer"].update(swimmer_metadata)
        return payload

    # Pick the requested event (or default to the first one with the most swims).
    requested_course = _canonical_course(course)
    selected: dict[str, Any] | None = None
    if event_name:
        for entry in catalog:
            if entry["event_name"] == event_name and (
                requested_course is None or entry["course"] == requested_course
            ):
                selected = entry
                break
    if selected is None:
        # Fall back to the entry with the most swims; tie-break alphabetically.
        selected = max(catalog, key=lambda e: (e["swim_count"], -ord(e["event_name"][:1] or "Z")))

    course_aliases = ("M", "S") if selected["course"] == "S" else (selected["course"],)
    swims = _fetch_event_swims(
        connection,
        swimmer_id,
        selected["event_name"],
        course_aliases,
    )

    formatted_swims: list[dict[str, Any]] = []
    for swim in swims:
        seconds = swim.get("time_seconds")
        swim_course = _canonical_course(str(swim.get("event_course") or selected["course"]))
        swim_year = 1996 + int(swim["season_id"]) + 1 if swim.get("season_id") is not None else None
        swim_contexts = contexts_for_age_groups(
            AGE_GROUPS,
            course=swim_course,
            cycle_year=swim_year,
        ) if swim_year is not None else display_contexts
        swim_metadata = group_metadata(
            swimmer.get("_birth_date"),
            swim.get("at_swim_age"),
            swim_contexts,
        )
        swim_age = standards_age_for_contexts(
            swimmer.get("_birth_date"),
            swim.get("at_swim_age"),
            swim_contexts,
        )
        formatted_swims.append(
            {
                "meet_id": int(swim["meet_id"]),
                "meet_name": swim.get("meet_name") or f"Meet {swim['meet_id']}",
                "meet_date": swim.get("meet_date"),
                "season_id": swim.get("season_id"),
                "round_name": swim.get("round_name"),
                "place_text": swim.get("place_text"),
                "flags": swim.get("flags"),
                "time_seconds": float(seconds) if seconds is not None else None,
                "time_text": swim.get("time_text") or _format_time_text(float(seconds)),
                "swimmer_age": swim.get("at_swim_age"),
                "age_group": age_group_for_age_fn(swim_age),
            }
        )

    _annotate_pbs(formatted_swims)
    age_up = _age_up_markers(formatted_swims)

    current_age_group = age_group_for_age_fn(current_age)
    course_label = _COURSE_LABELS.get(selected["course"], selected["course"])
    standards = _national_standards_for(
        current_age_group,
        str(swimmer["gender"]),
        selected["event_name"],
        course_label,
    )
    illinois = _illinois_cuts_for(
        current_age,
        str(swimmer["gender"]),
        selected["event_name"],
        course_label,
    )

    payload = {
        "swimmer": {
            "swimmer_id": swimmer["swimmer_id"],
            "name": swimmer["name"],
            "gender": swimmer["gender"],
            "swimmer_age": swimmer.get("swimmer_age"),
            "age_group": current_age_group,
        },
        "available_events": catalog,
        "selection": {
            "event_name": selected["event_name"],
            "course": selected["course"],
            "course_label": course_label,
        },
        "swims": formatted_swims,
        "national_standards": standards,
        "illinois_cuts": illinois,
        "age_up_markers": age_up,
    }
    if age_contexts:
        payload["swimmer"].update(swimmer_metadata)
    return payload
