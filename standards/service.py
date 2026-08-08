from __future__ import annotations

import logging
from typing import Any

from shared.constants import SPREADSHEET_COURSE, STANDARD_LABEL_ORDER
from shared.meet_filters import resolve_standard_rule
from shared.time_utils import (
    age_group_for_age,
    event_sort_key,
    illinois_age_label,
    normalize_round_name,
    standards_course,
    standards_event_name,
    standards_gender,
)

from .loader import load_illinois_standards, load_national_standards


logger = logging.getLogger(__name__)

SENIOR_MEET_LEVELS_BY_COURSE = {
    "SCY": (
        ("winter_senior_regional", "Regionals", "cutoff-regional", "Winter"),
        ("winter_senior_champs", "Championships", "cutoff-age-group", "Winter"),
    ),
    "LCM": (
        ("summer_senior_regional", "Regionals", "cutoff-regional", "Summer"),
        ("summer_senior_champs", "Championships", "cutoff-age-group", "Summer"),
    ),
    "SCM": (
        ("winter_senior_regional", "Winter Regionals", "cutoff-regional", "Winter"),
        ("winter_senior_champs", "Winter Championships", "cutoff-age-group", "Winter"),
        ("summer_senior_regional", "Summer Regionals", "cutoff-regional", "Summer"),
        ("summer_senior_champs", "Summer Championships", "cutoff-age-group", "Summer"),
    ),
}


def _empty_illinois_qualifiers(age_label: str | None = None) -> dict[str, Any]:
    return {
        "illinois_age_label": age_label,
        "regional_cut": None,
        "regional_qualified": False,
        "age_group_cut": None,
        "age_group_qualified": False,
        "senior_cuts": [],
    }


def national_standards_payload() -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for (age_group, gender, event, course), values in load_national_standards().items():
        payload.append(
            {
                "age_group": age_group,
                "gender": gender,
                "event": event,
                "course": course,
                "standards": values,
            }
        )
    logger.info("built national standards payload rows=%s", len(payload))
    return payload


def classify_illinois_qualifiers(result: dict[str, Any], gender: str) -> dict[str, Any]:
    current_age = result.get("current_swimmer_age")
    if current_age is not None and illinois_age_label(current_age) is None:
        return _empty_illinois_qualifiers()

    age = current_age
    if age is None:
        age = result.get("swimmer_age")
    age_label = illinois_age_label(age)
    event_name = standards_event_name(result)
    course = standards_course(result.get("event_course"))
    standards_gender_value = standards_gender(gender)
    time_seconds = result.get("time_seconds")
    if not age_label or not event_name or not course or not standards_gender_value or time_seconds in (None, ""):
        return _empty_illinois_qualifiers(age_label)

    lookup = load_illinois_standards()
    numeric_time = float(time_seconds)
    if age_label == "15-18":
        senior_cuts: list[dict[str, Any]] = []
        for meet_level, label, style, season in SENIOR_MEET_LEVELS_BY_COURSE.get(course, ()):
            cut = lookup.get((age_label, standards_gender_value, event_name, course, meet_level))
            if cut is None:
                continue
            senior_cuts.append(
                {
                    "meet_level": meet_level,
                    "label": label,
                    "style": style,
                    "season": season,
                    "time": cut["time"],
                    "seconds": cut["seconds"],
                    "qualified": numeric_time <= cut["seconds"],
                }
            )
        payload = _empty_illinois_qualifiers(age_label)
        payload["senior_cuts"] = senior_cuts
        return payload

    regional = lookup.get((age_label, standards_gender_value, event_name, course, "regional"))
    age_group_cut = lookup.get((age_label, standards_gender_value, event_name, course, "age_group_champs"))
    return {
        "illinois_age_label": age_label,
        "regional_cut": regional["time"] if regional else None,
        "regional_qualified": bool(regional and numeric_time <= regional["seconds"]),
        "age_group_cut": age_group_cut["time"] if age_group_cut else None,
        "age_group_qualified": bool(age_group_cut and numeric_time <= age_group_cut["seconds"]),
        "senior_cuts": [],
    }


def spreadsheet_cut_rows(age: int | None, gender: str, columns: list[str], *, course: str = SPREADSHEET_COURSE) -> list[dict[str, Any]]:
    age_label = illinois_age_label(age)
    standards_gender_value = standards_gender(gender)
    if age_label is None or standards_gender_value is None:
        return []

    lookup = load_illinois_standards()
    rows: list[dict[str, Any]] = []
    meet_levels = SENIOR_MEET_LEVELS_BY_COURSE.get(course, ()) if age_label == "15-18" else (
        ("regional", "Regionals", "cutoff-regional", ""),
        ("age_group_champs", "Age Groups", "cutoff-age-group", ""),
    )
    for meet_level, label, style, season in meet_levels:
        cells: dict[str, str | None] = {}
        has_value = False
        for event in columns:
            match = lookup.get((age_label, standards_gender_value, event, course, meet_level))
            value = match["time"] if match else None
            cells[event] = value
            has_value = has_value or value is not None
        if has_value:
            rows.append({"label": label, "style": style, "season": season, "meet_level": meet_level, "cells": cells})
    return rows


def spreadsheet_cell_payload(row: dict[str, Any], gender: str) -> dict[str, Any]:
    qualifiers = classify_illinois_qualifiers(row, gender)
    label, label_class = _spreadsheet_national_standard(row, gender)
    return {
        "time_text": row["time_text"],
        "time_seconds": row["time_seconds"],
        "round_name": normalize_round_name(row.get("round_name")),
        "meet_name": row.get("meet_name"),
        "meet_date": row.get("meet_date"),
        "illinois_age_label": qualifiers["illinois_age_label"],
        "regional_cut": qualifiers["regional_cut"],
        "regional_qualified": qualifiers["regional_qualified"],
        "age_group_cut": qualifiers["age_group_cut"],
        "age_group_qualified": qualifiers["age_group_qualified"],
        "senior_cuts": qualifiers.get("senior_cuts", []),
        "standard_label": label,
        "standard_class": label_class,
    }


def _spreadsheet_national_standard(row: dict[str, Any], gender: str) -> tuple[str | None, str]:
    """National-standard classification matching the JS `classifyCell` logic
    in `static/sheet.js` so the inspector pane and the grid cell agree."""
    age_group = age_group_for_age(row.get("current_swimmer_age"))
    if age_group is None:
        age_group = age_group_for_age(row.get("swimmer_age"))
    event_name = standards_event_name(row)
    course = standards_course(row.get("event_course"))
    standards_gender_value = standards_gender(gender)
    time_seconds = row.get("time_seconds")
    if not age_group or not event_name or not course or not standards_gender_value or time_seconds in (None, ""):
        return None, "standard-none"
    candidates = load_national_standards().get((age_group, standards_gender_value, event_name, course), [])
    label = None
    for candidate in candidates:
        if float(time_seconds) <= candidate["seconds"]:
            label = candidate["label"]
            break
    return label, f"standard-{(label or 'none').lower()}"


def classify_standard(result: dict[str, Any], gender: str) -> dict[str, Any]:
    rule = resolve_standard_rule(result)
    if rule is not None:
        current_age = result.get("current_swimmer_age")
        age = current_age
        if age is None:
            age = result.get("swimmer_age")
        age_label = illinois_age_label(age)
        event_name = standards_event_name(result)
        course = standards_course(result.get("event_course"))
        standards_gender_value = standards_gender(gender)
        time_seconds = result.get("time_seconds")
        if age_label and event_name and course and standards_gender_value and time_seconds not in (None, ""):
            cut = load_illinois_standards().get(
                (age_label, standards_gender_value, event_name, course, rule["meet_level"])
            )
            if cut is not None and float(time_seconds) <= cut["seconds"]:
                logger.debug("classified illinois standard profile=%s", rule["profile"])
                return {
                    "standard_label": rule["label"],
                    "standard_class": "cutoff-age-group" if rule["meet_level"] == "age_group_champs" else "cutoff-regional",
                    "age_group": age_group_for_age(age),
                    "standard_profile": rule["profile"],
                }

    age_group = age_group_for_age(result.get("current_swimmer_age"))
    if age_group is None:
        age_group = age_group_for_age(result.get("swimmer_age"))
    event_name = standards_event_name(result)
    course = standards_course(result.get("event_course"))
    standards_gender_value = standards_gender(gender)
    time_seconds = result.get("time_seconds")
    if not age_group or not event_name or not course or not standards_gender_value or time_seconds in (None, ""):
        return {"standard_label": None, "standard_class": "standard-none", "age_group": age_group}

    key = (age_group, standards_gender_value, event_name, course)
    candidates = load_national_standards().get(key, [])
    label = None
    for candidate in candidates:
        if float(time_seconds) <= candidate["seconds"]:
            label = candidate["label"]
            break
    standard_class = f"standard-{(label or 'none').lower()}"
    return {
        "standard_label": label,
        "standard_class": standard_class,
        "age_group": age_group,
        "standard_profile": "usa_motivational",
    }


def spreadsheet_columns(age_group: str, gender: str, *, course: str = SPREADSHEET_COURSE) -> list[str]:
    if not age_group or not gender:
        return []
    standards_gender_value = standards_gender(gender)
    if standards_gender_value is None:
        return []
    events = {
        event
        for (standard_age_group, standard_gender, event, standard_course) in load_national_standards().keys()
        if standard_age_group == age_group and standard_gender == standards_gender_value and standard_course == course
    }
    return sorted(events, key=event_sort_key)


def individual_event_catalog(course: str) -> list[dict[str, Any]]:
    events = {
        event
        for (_, _, event, standard_course) in load_national_standards().keys()
        if standard_course == course and not event.endswith("-R")
    }
    stroke_labels = {"FR": "Free", "BK": "Back", "BR": "Breast", "FL": "Fly", "IM": "IM"}
    catalog: list[dict[str, Any]] = []
    for event in sorted(events, key=event_sort_key):
        try:
            distance_text, stroke = event.split(" ", 1)
            distance = int(distance_text)
        except ValueError:
            continue
        if stroke not in stroke_labels:
            continue
        catalog.append(
            {
                "event_key": event,
                "distance": distance,
                "stroke": stroke,
                "label": f"{distance} {stroke_labels[stroke]}",
                "course": course,
                "is_relay": False,
            }
        )
    return catalog


def spreadsheet_standard_rows(age_group: str, gender: str, columns: list[str], *, course: str = SPREADSHEET_COURSE) -> list[dict[str, Any]]:
    standards_gender_value = standards_gender(gender)
    if standards_gender_value is None:
        return []
    lookup = load_national_standards()
    key_prefix = (age_group, standards_gender_value)
    rows: list[dict[str, Any]] = []
    for label in STANDARD_LABEL_ORDER:
        cells: dict[str, str | None] = {}
        for event in columns:
            matches = lookup.get((key_prefix[0], key_prefix[1], event, course), [])
            match = next((item for item in matches if item["label"] == label), None)
            cells[event] = match["time"] if match else None
        rows.append({"label": label, "cells": cells})
    return rows
