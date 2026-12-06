from __future__ import annotations

import logging
import json
import re
from uuid import uuid4
from typing import Any

from swimresults.shared.constants import SPREADSHEET_COURSE, STANDARD_LABEL_ORDER
from swimresults.shared.time_utils import (
    parse_swim_time_text,
    format_swim_time_seconds,
    age_group_for_age,
    event_sort_key,
    illinois_age_label,
    normalize_round_name,
    standards_course,
    standards_event_name,
    standards_gender,
    age_matches_group,
)
from swimresults.shared.commands import CommandError
from swimresults.shared.public_ids import stable_public_id
from swimresults.shared.standard_tables import (
    StandardTableScope,
    STANDARD_COURSES,
    standard_css_class,
    standard_groups_overlap,
    AchievementAppearance,
    STANDARD_AGE_GROUPS,
    standard_age_sort_key,
)
from swimresults.platform.transactions import transaction
from swimresults.results.standards import repository

from swimresults.results.standards.loader import (
    load_catalog_events,
    load_illinois_standards,
    load_national_standards,
)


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


def _standards_age(result: dict[str, Any]) -> int | None:
    for key in ("competition_age", "group_age", "current_swimmer_age", "swimmer_age"):
        value = result.get(key)
        if value in (None, ""):
            continue
        try:
            return int(value)
        except (TypeError, ValueError):
            continue
    return None


def national_standards_payload() -> list[dict[str, Any]]:
    payload: list[dict[str, Any]] = []
    for (age_group, gender, event, course), values in load_national_standards(read_only=True).items():
        payload.append(
            {
                "age_group": age_group,
                "gender": gender,
                "event": event,
                "course": course,
                "standards": [
                    {
                        "label": value["label"],
                        "time": value["time"],
                        "seconds": value["seconds"],
                        "appearance": value["appearance"].copy(),
                    }
                    for value in values
                ],
            }
        )
    logger.info("built national standards payload rows=%s", len(payload))
    return payload


def classify_illinois_qualifiers(result: dict[str, Any], gender: str, *, lookup=None) -> dict[str, Any]:
    current_age = _standards_age(result)
    if current_age is not None and illinois_age_label(current_age) is None:
        return _empty_illinois_qualifiers()

    age = current_age
    age_label = illinois_age_label(age)
    event_name = standards_event_name(result)
    course = standards_course(result.get("event_course"))
    standards_gender_value = standards_gender(gender)
    time_seconds = result.get("time_seconds")
    if (
        not age_label
        or not event_name
        or not course
        or not standards_gender_value
        or time_seconds in (None, "")
    ):
        return _empty_illinois_qualifiers(age_label)

    if lookup is None:
        lookup = load_illinois_standards()
    numeric_time = float(time_seconds)
    if age_label == "15-18":
        senior_cuts: list[dict[str, Any]] = []
        for meet_level, label, style, season in SENIOR_MEET_LEVELS_BY_COURSE.get(
            course, ()
        ):
            cut = lookup.get(
                (age_label, standards_gender_value, event_name, course, meet_level)
            )
            if cut is None:
                continue
            senior_cuts.append(
                {
                    "meet_level": meet_level,
                    "label": f"{season} {cut['label']}"
                    if course == "SCM"
                    else cut["label"],
                    "style": style,
                    "season": season,
                    "appearance": cut["appearance"].copy(),
                    "time": cut["time"],
                    "seconds": cut["seconds"],
                    "qualified": numeric_time <= cut["seconds"],
                    **({"profile": "club_standard"} if cut.get("custom") else {}),
                }
            )
        payload = _empty_illinois_qualifiers(age_label)
        payload["senior_cuts"] = senior_cuts
        return payload

    regional = lookup.get(
        (age_label, standards_gender_value, event_name, course, "regional")
    )
    age_group_cut = lookup.get(
        (age_label, standards_gender_value, event_name, course, "age_group_champs")
    )
    return {
        "illinois_age_label": age_label,
        "regional_cut": regional["time"] if regional else None,
        "regional_qualified": bool(regional and numeric_time <= regional["seconds"]),
        "age_group_cut": age_group_cut["time"] if age_group_cut else None,
        "age_group_qualified": bool(
            age_group_cut and numeric_time <= age_group_cut["seconds"]
        ),
        "senior_cuts": [],
        **(
            {
                "regional_appearance": regional["appearance"].copy(),
                "regional_label": regional["label"],
                **({"regional_profile": "club_standard"} if regional.get("custom") else {}),
            }
            if regional
            else {}
        ),
        **(
            {
                "age_group_appearance": age_group_cut["appearance"].copy(),
                "age_group_label": age_group_cut["label"],
                **({"age_group_profile": "club_standard"} if age_group_cut.get("custom") else {}),
            }
            if age_group_cut
            else {}
        ),
    }


def spreadsheet_cut_rows(
    age: int | None,
    gender: str,
    columns: list[str],
    *,
    course: str = SPREADSHEET_COURSE,
) -> list[dict[str, Any]]:
    age_label = illinois_age_label(age)
    standards_gender_value = standards_gender(gender)
    if age_label is None or standards_gender_value is None:
        return []

    lookup = load_illinois_standards()
    rows: list[dict[str, Any]] = []
    meet_levels = (
        SENIOR_MEET_LEVELS_BY_COURSE.get(course, ())
        if age_label == "15-18"
        else (
            ("regional", "Regionals", "cutoff-regional", ""),
            ("age_group_champs", "Age Groups", "cutoff-age-group", ""),
        )
    )
    for meet_level, label, style, season in meet_levels:
        cells: dict[str, str | None] = {}
        has_value = False
        appearance = None
        for event in columns:
            match = lookup.get(
                (age_label, standards_gender_value, event, course, meet_level)
            )
            value = match["time"] if match else None
            cells[event] = value
            has_value = has_value or value is not None
            if match:
                appearance = match["appearance"]
                label = (
                    f"{season} {match['label']}"
                    if course == "SCM" and season
                    else match["label"]
                )
        if has_value:
            rows.append(
                {
                    "label": label,
                    "style": style,
                    "season": season,
                    "meet_level": meet_level,
                    "cells": cells,
                    **({"appearance": appearance.copy()} if appearance else {}),
                }
            )
    return rows


def apply_qualification_appearance(classification, qualifiers):
    qualifier_appearance = (
        qualifiers.get("age_group_appearance")
        if qualifiers["age_group_qualified"]
        else qualifiers.get("regional_appearance")
        if qualifiers["regional_qualified"]
        else None
    )
    senior = [
        cut
        for cut in qualifiers.get("senior_cuts", [])
        if cut["qualified"] and cut.get("appearance")
    ]
    if senior:
        qualifier_appearance = min(senior, key=lambda cut: cut["seconds"])["appearance"]
    if qualifier_appearance:
        classification["standard_appearance"] = (
            AchievementAppearance.from_value(qualifier_appearance)
            .over(
                AchievementAppearance.from_value(
                    classification.get("standard_appearance")
                )
            )
            .as_dict()
        )
    return classification


def current_club_achievements(comparison):
    badges = []
    if comparison.get("standard_profile") == "club_standard" and comparison.get("standard_label"):
        badges.append({"label": comparison["standard_label"], "css_class": comparison["standard_class"],
                       "appearance": comparison["standard_appearance"]})
    for prefix, style in (("regional", "cutoff-regional"), ("age_group", "cutoff-age-group")):
        if (comparison.get(f"{prefix}_profile") == "club_standard" and comparison.get(f"{prefix}_qualified")
                and (prefix != "regional" or not comparison.get("age_group_qualified"))):
            badges.append({"label": comparison[f"{prefix}_label"], "css_class": style,
                           "appearance": comparison[f"{prefix}_appearance"]})
    senior = comparison.get("senior_cuts", [])
    for cut in senior:
        if cut.get("profile") == "club_standard" and cut["qualified"]:
            if cut["style"] == "cutoff-regional" and any(item["qualified"] and item["style"] == "cutoff-age-group" for item in senior):
                continue
            badges.append({"label": cut["label"], "css_class": cut["style"], "appearance": cut["appearance"]})
    return badges


def spreadsheet_cell_payload(
    row: dict[str, Any], gender: str, *, candidate_lookup=None, illinois_lookup=None,
) -> dict[str, Any]:
    comparison = {
        "competition_age": row.get("competition_age"),
        "group_age": row.get("group_age"),
        "event_distance": row.get("event_distance"),
        "event_stroke": row.get("event_stroke"),
        "event_course": row.get("event_course"),
        "time_seconds": row["time_seconds"] if row["time_seconds"] and float(row["time_seconds"]) > 0 else None,
    }
    candidates = None
    if candidate_lookup is not None:
        candidates = candidate_lookup(
            _standards_age(comparison), gender, standards_event_name(comparison),
            standards_course(comparison["event_course"]),
        )
    qualifiers = classify_illinois_qualifiers(comparison, gender, lookup=illinois_lookup)
    classification = apply_qualification_appearance(
        classify_standard(comparison, gender, candidates=candidates, include_comparison_cuts=True),
        qualifiers,
    )
    return {
        "time_text": row["time_text"],
        "time_seconds": row["time_seconds"],
        "round_name": normalize_round_name(row.get("round_name")),
        "meet_name": row.get("meet_name"),
        "meet_date": row.get("meet_date"),
        "is_manual_pb": bool(row.get("is_manual_pb")),
        "manual_pb_season_id": (
            int(row["season_id"])
            if row.get("is_manual_pb") and row.get("season_id") is not None
            else None
        ),
        **qualifiers,
        **classification,
        "standards_basis": {"kind": "current_comparison"},
    }


def classify_standard(
    result: dict[str, Any], gender: str, *, candidates=None, include_comparison_cuts=False,
) -> dict[str, Any]:
    age = _standards_age(result)
    age_group = age_group_for_age(age)
    event_name = standards_event_name(result)
    course = standards_course(result.get("event_course"))
    standards_gender_value = standards_gender(gender)
    time_seconds = result.get("time_seconds")
    if (
        not age_group
        or not event_name
        or not course
        or not standards_gender_value
        or time_seconds in (None, "")
    ):
        return {
            "standard_label": None,
            "standard_class": "standard-none",
            "standard_appearance": None,
            "age_group": age_group,
            **({"standard_seconds": None, "next_standard": None} if include_comparison_cuts else {}),
        }

    if candidates is None:
        candidates = _standard_candidates(age, gender, event_name, course)
    label = None
    profile = "usa_motivational"
    appearance = None
    numeric_time = float(time_seconds)
    achieved = [
        candidate
        for candidate in candidates
        if numeric_time <= candidate["seconds"]
    ]
    if achieved:
        winner = achieved[0]
        label = winner["label"]
        if winner.get("custom"):
            profile = "club_standard"
        appearance = AchievementAppearance.from_value(winner["appearance"])
    colored = next(
        (
            candidate
            for candidate in achieved
            if candidate["appearance"]["color"] is not None
        ),
        None,
    )
    standard_class = standard_css_class(colored["label"] if colored else None)
    if appearance:
        appearance = appearance.with_inherited_color(
            AchievementAppearance.from_value(colored["appearance"]) if colored else None
        ).as_dict()
    classification = {
        "standard_label": label,
        "standard_class": standard_class,
        "age_group": age_group,
        "standard_profile": profile,
        "standard_appearance": appearance,
    }
    if include_comparison_cuts:
        faster = max(
            (cut for cut in candidates if cut["seconds"] < numeric_time),
            key=lambda cut: cut["seconds"],
            default=None,
        )
        classification["standard_seconds"] = achieved[0]["seconds"] if achieved else None
        classification["next_standard"] = (
            {"label": faster["label"], "seconds": faster["seconds"]} if faster else None
        )
    return classification


def spreadsheet_columns(
    age_group: str, gender: str, *, course: str = SPREADSHEET_COURSE
) -> list[str]:
    if not age_group or not gender:
        return []
    standards_gender_value = standards_gender(gender)
    if standards_gender_value is None:
        return []
    events = {
        event
        for (
            standard_age_group,
            standard_gender,
            event,
            standard_course,
        ) in load_catalog_events()
        if standard_age_group == age_group
        and standard_gender == standards_gender_value
        and standard_course == course
    }
    events.update(
        event
        for standard_age_group, standard_gender, event, standard_course in load_national_standards(read_only=True)
        if standard_groups_overlap(age_group, standard_age_group)
        and standard_gender == standards_gender_value
        and standard_course == course
    )
    return sorted(events, key=event_sort_key)


def individual_event_catalog(course: str) -> list[dict[str, Any]]:
    return _individual_event_catalog(course, load_catalog_events())


def _individual_event_catalog(course, keys):
    events = {
        event
        for (_, _, event, standard_course) in keys
        if standard_course == course and not event.endswith("-R")
    }
    stroke_labels = {
        "FR": "Free",
        "BK": "Back",
        "BR": "Breast",
        "FL": "Fly",
        "IM": "IM",
    }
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


def spreadsheet_standard_rows(
    age_group: str, gender: str, columns: list[str], *, course: str = SPREADSHEET_COURSE
) -> list[dict[str, Any]]:
    standards_gender_value = standards_gender(gender)
    if standards_gender_value is None:
        return []
    lookup = load_national_standards(read_only=True)
    key_prefix = (age_group, standards_gender_value)
    rows: list[dict[str, Any]] = []
    labels = [
        label
        for label in STANDARD_LABEL_ORDER
        if any(
            item["label"] == label and not item.get("custom")
            for event in columns
            for item in lookup.get(
                (age_group, standards_gender_value, event, course), []
            )
        )
    ]
    for label in labels:
        cells: dict[str, str | None] = {}
        for event in columns:
            matches = lookup.get((key_prefix[0], key_prefix[1], event, course), [])
            match = next(
                (
                    item
                    for item in matches
                    if item["label"] == label and not item.get("custom")
                ),
                None,
            )
            cells[event] = match["time"] if match else None
        rows.append(
            {
                "label": label,
                "cells": cells,
                "appearance": AchievementAppearance.for_label(label).as_dict(),
            }
        )
    return rows


def standard_candidates(age, gender, event, course):
    from flask import has_request_context

    candidates = _standard_candidates(age, gender, event, course)
    if has_request_context():
        return [{**row, "appearance": row["appearance"].copy()} for row in candidates]
    return candidates


def _standard_candidates(age, gender, event, course):
    from flask import g, has_request_context
    if has_request_context():
        from swimresults.results.standards.cache import request_snapshot
        request_snapshot()

    gender_value = standards_gender(gender)
    key = (age, gender_value, event, course)
    cache = None
    if has_request_context():
        if "standard_candidates" not in g:
            g.standard_candidates = {}
        cache = g.standard_candidates
        if key in cache:
            return cache[key]
    lookup = load_national_standards(gender=gender_value, event=event, course=course)
    keys = {
        group
        for group, candidate_gender, candidate_event, candidate_course in lookup
        if (candidate_gender, candidate_event, candidate_course)
        == (gender_value, event, course)
        and age_matches_group(age, group)
    }
    candidates = sorted(
        (
            item
            for group in keys
            for item in lookup.get((group, gender_value, event, course), [])
        ),
        key=lambda item: (item["seconds"], item["label"]),
    )
    if cache is not None:
        cache[key] = candidates
    return candidates


def custom_standard_rows(age_groups, gender, columns, course):
    from flask import has_request_context

    from swimresults.results.standards.cache import active_collection, request_snapshot
    if not has_request_context() and active_collection() is None:
        return []
    rows = {}
    for item in request_snapshot().rows:
        if (
            not item.get("custom")
            or item["family"] != "national"
            or item["gender"] != standards_gender(gender)
            or item["course"] != course
            or not any(
                standard_groups_overlap(item["age_group"], group)
                for group in age_groups
            )
        ):
            continue
        key = (item["source"], item["age_group"], item["standard"])
        row = rows.get(key)
        if row is None:
            row = rows[key] = {
                "custom": True,
                "label": f"{item['standard']} · {item['source_name']} · {item['age_group']}",
                "style": standard_css_class(
                    item["standard"] if item["appearance"]["color"] else None
                ),
                "appearance": item["appearance"].copy(),
                "cells": {event: None for event in columns},
            }
        if item["event"] in row["cells"]:
            row["cells"][item["event"]] = item["time"]
    return list(rows.values())


REFERENCE_NAMES = {
    "national": "USA Swimming Motivational Standards",
    "regional": "Illinois Regionals",
    "age_group_champs": "Illinois Age Groups",
    "winter_senior": "Illinois Winter Senior",
    "summer_senior": "Illinois Summer Senior",
}


def standard_series_key(row):
    if row["family"] == "national":
        return "national"
    level = row.get("meet_level") or ""
    if level in {"regional", "age_group_champs"}:
        return "illinois_age_group"
    return "winter_senior" if level.startswith("winter_senior") else "summer_senior" if level.startswith("summer_senior") else row["source"]


def reference_key(row):
    if row["family"] == "illinois" and row.get("meet_level") in {
        "regional",
        "age_group_champs",
    }:
        return "illinois_age_group:" + row["source_season"]
    return row["source"]


def list_standard_sets(connection, *, include_removed=False):
    from swimresults.shared.standard_applicability import StandardApplicability, StandardScope
    references = {}
    for row in repository.reference_sets(connection):
        key = reference_key(row)
        if key not in references:
            level = row.get("meet_level") or "national"
            category = next(
                (key for key in REFERENCE_NAMES if level.startswith(key)), level
            )
            references[key] = {
                "standard_set_id": stable_public_id("standard", key),
                "name": "Illinois Age Groups and Regionals"
                if key.startswith("illinois_age_group:")
                else REFERENCE_NAMES.get(
                    category, row["source"].replace("_", " ").title()
                ),
                "reference_source": key,
                "scope": StandardScope.GLOBAL,
                "replaces_standard_set_id": None,
                "enabled": True,
                "removed": False,
                "revision": 0,
                "source_season": row["source_season"],
                "source_url": row["source_url"],
                **StandardApplicability.from_value(row).as_dict(),
                "sources": [],
                "source_urls": [],
            }
        references[key]["sources"].append(row["source"])
        if row["source_url"] not in references[key]["source_urls"]:
            references[key]["source_urls"].append(row["source_url"])
    custom = []
    for row in repository.standard_sets(connection):
        if row["reference_source"]:
            item = references.get(row["reference_source"])
            if item is not None:
                item.update({key: value for key, value in row.items() if key not in {"applies_from_season", "applies_through_season"}})
        else:
            custom.append({**row, "scope": StandardScope.CLUB})
    return [
        {**item, "applicability_label": StandardApplicability.from_value(item).label}
        for item in [*references.values(), *custom]
        if include_removed or not item["removed"]
    ]


def standard_set_detail(connection, standard_set_id, *, include_removed=False):
    item = next(
        (
            item
            for item in list_standard_sets(connection, include_removed=include_removed)
            if item["standard_set_id"] == standard_set_id
        ),
        None,
    )
    if item is None:
        raise CommandError("not_found", "Standard not found.", 404)
    if item["reference_source"]:
        tabs = {}
        for row in repository.reference_rows(connection):
            if row["source"] not in item["sources"]:
                continue
            if row["event"].endswith("-R"):
                continue
            key = (row["age_group"], row["gender"], row["course"])
            tab = tabs.setdefault(
                key,
                {
                    "age_group": "9 & under"
                    if row["age_group"] == "9&U"
                    else row["age_group"],
                    "gender": "M" if row["gender"] == "Male" else "F",
                    "course": row["course"],
                    "rows": [],
                },
            )
            label = row.get("standard") or ILLINOIS_REFERENCE_LABELS.get(
                row.get("meet_level"), "Qualification"
            )
            achievement = next((r for r in tab["rows"] if r["label"] == label), None)
            if achievement is None:
                achievement = {
                    "label": label,
                    "times": {},
                    "appearance": AchievementAppearance.for_label(label).as_dict(),
                }
                if row.get("meet_level"):
                    achievement["meet_level"] = row["meet_level"]
                tab["rows"].append(achievement)
            achievement["times"][row["event"]] = format_swim_time_seconds(
                float(row["seconds"])
            )
        tables = list(tabs.values())
    else:
        tables = [
            {
                "age_group": tab["age_group"],
                "gender": tab["gender"],
                "course": tab["course"],
                "rows": json.loads(tab["rows_json"]),
            }
            for tab in repository.standard_tables(connection, standard_set_id)
        ]
    tables.sort(
        key=lambda tab: (
            standard_age_sort_key(tab["age_group"]),
            tab["gender"],
            STANDARD_COURSES.index(tab["course"]),
        )
    )
    return {**item, "tables": tables}


ILLINOIS_REFERENCE_LABELS = {
    "regional": "Regional",
    "age_group_champs": "State",
    "winter_senior_regional": "Regional",
    "winter_senior_champs": "State",
    "summer_senior_regional": "Regional",
    "summer_senior_champs": "State",
}


def validate_standard_tables(tables, *, event_catalog=None):
    if (
        not isinstance(tables, list)
        or not 1 <= len(tables) <= len(STANDARD_AGE_GROUPS) * 6
    ):
        raise CommandError("invalid_tables", "Choose at least one age and gender.")
    catalog = event_catalog if event_catalog is not None else {
        course: {item["event_key"] for item in individual_event_catalog(course)}
        for course in STANDARD_COURSES
    }
    normalized, seen, populated = [], set(), False
    for tab in tables:
        if not isinstance(tab, dict):
            raise CommandError(
                "invalid_tables", "Each table needs an age, gender, and course."
            )
        try:
            scope = StandardTableScope(
                tab.get("age_group"), tab.get("gender"), tab.get("course")
            )
        except (ValueError, TypeError) as exc:
            raise CommandError("invalid_tables", str(exc)) from exc
        if scope.key in seen:
            raise CommandError(
                "invalid_tables", "Each age, gender, and course table must be unique."
            )
        seen.add(scope.key)
        raw_rows = tab.get("rows")
        if not isinstance(raw_rows, list) or len(raw_rows) > 24:
            raise CommandError("invalid_tables", "Use up to 24 achievements per table.")
        rows, labels = [], set()
        for row in raw_rows:
            if (
                not isinstance(row, dict)
                or not isinstance(row.get("label"), str)
                or not isinstance(row.get("times"), dict)
            ):
                raise CommandError(
                    "invalid_tables", "Each achievement needs a name and event times."
                )
            label = row["label"].strip()
            if (
                not label
                or len(label) > 60
                or any(ord(c) < 32 for c in label)
                or label.casefold() in labels
            ):
                raise CommandError(
                    "invalid_tables",
                    "Achievement names must be unique within a table and contain 1–60 characters.",
                )
            labels.add(label.casefold())
            times = {}
            for event, value in row["times"].items():
                if event not in catalog[scope.course] or not isinstance(value, str):
                    raise CommandError(
                        "invalid_tables", "Choose an individual event from the table."
                    )
                text = value.strip()
                if not text:
                    continue
                if not re.fullmatch(r"(?:\d{1,3}:)?\d{1,2}(?:\.\d{1,2})?", text):
                    raise CommandError(
                        "invalid_time",
                        f"Enter a time such as 28.50 or 1:02.35 for {label}, {event}.",
                    )
                if ":" in text and float(text.split(":")[1]) >= 60:
                    raise CommandError(
                        "invalid_time", "Seconds after a colon must be less than 60."
                    )
                seconds = parse_swim_time_text(text)
                if seconds is None or not 0 < seconds < 86400:
                    raise CommandError(
                        "invalid_time", "Times must be positive and less than 24 hours."
                    )
                times[event] = format_swim_time_seconds(seconds)
            populated = populated or bool(times)
            achievement = {"label": label, "times": times}
            if row.get("meet_level") is not None:
                if row["meet_level"] not in ILLINOIS_REFERENCE_LABELS:
                    raise CommandError(
                        "invalid_tables", "Choose a supported qualification level."
                    )
                achievement["meet_level"] = row["meet_level"]
            if "appearance" in row:
                try:
                    achievement["appearance"] = AchievementAppearance.from_value(
                        row["appearance"], label
                    ).as_dict()
                except (TypeError, ValueError) as exc:
                    raise CommandError("invalid_appearance", str(exc)) from exc
            rows.append(achievement)
        normalized.append(
            {
                "age_group": scope.age_group,
                "gender": scope.gender,
                "course": scope.course,
                "rows": rows,
            }
        )
    if not populated:
        raise CommandError(
            "invalid_tables", "Enter at least one achievement time before saving."
        )
    return normalized


def save_standard_set(connection, payload, *, standard_set_id=None, action="save", actor="system"):
    from flask import g, has_request_context
    from swimresults.shared.standard_applicability import MIN_STANDARD_SEASON, StandardApplicability, StandardScope

    if has_request_context():
        for key in ("standards_snapshot", "standards_collection", "national_standard_lookup",
                    "national_standard_row_groups", "standard_candidates"):
            g.pop(key, None)
    with transaction(connection):
        item = standard_set_detail(connection, standard_set_id, include_removed=action == "apply") if standard_set_id else None
        if item and (type(payload.get("revision")) is not int or payload["revision"] != item["revision"]):
            raise CommandError("revision_conflict", "This standard changed. Reload it before saving.", 409)
        if item and not StandardScope(item["scope"]).editable and (
            action == "save" or any(key in payload for key in ("applies_from_season", "applies_through_season", "tables", "name"))
        ):
            raise CommandError("read_only", "Global standards are read-only. Copy and edit to make a club correction.", 403)
        if action == "delete":
            if item["scope"] == StandardScope.GLOBAL:
                item.update(enabled=False, removed=True)
            else:
                item["revision"] += 1
                repository.record_revision(connection, item, "delete", actor)
                repository.delete_set(connection, standard_set_id)
                return {"standard_set_id": standard_set_id, "deleted": True}
        elif action == "apply":
            if type(payload.get("enabled")) is not bool:
                raise CommandError("invalid_command", "Choose whether to apply this standard.")
            item["enabled"] = payload["enabled"]
            if item["enabled"]:
                item["removed"] = False
        else:
            name = payload.get("name")
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100 or any(ord(c) < 32 for c in name):
                raise CommandError("invalid_name", "Name your standard using 1–100 characters.")
            tables = validate_standard_tables(payload.get("tables"))
            original = None
            if not standard_set_id and payload.get("copy_from"):
                original = standard_set_detail(connection, payload["copy_from"])
                if type(payload.get("copy_revision")) is not int or payload["copy_revision"] != original["revision"]:
                    raise CommandError("revision_conflict", "The source standard changed. Copy it again before saving.", 409)
            defaults = item or original or {}
            try:
                applicability = StandardApplicability.from_value({
                    key: payload.get(key, defaults.get(key))
                    for key in ("applies_from_season", "applies_through_season")
                })
            except ValueError as exc:
                raise CommandError("invalid_seasons", str(exc)) from exc
            if item is None:
                item = {"standard_set_id": uuid4().hex, "reference_source": None, "scope": StandardScope.CLUB,
                        "replaces_standard_set_id": (original.get("replaces_standard_set_id") or original["standard_set_id"]) if original else None,
                        "enabled": True, "removed": False, "revision": 0}
            item.update(name=name.strip(), **applicability.as_dict())
            if payload.get("new_version"):
                if payload["new_version"] is not True or not original or original["scope"] == StandardScope.GLOBAL or standard_set_id:
                    raise CommandError("invalid_version", "Choose a club standard to create a season version.")
                first = applicability.applies_from_season
                previous = StandardApplicability.from_value(original)
                if first is None or first <= MIN_STANDARD_SEASON or (previous.applies_from_season is not None and first <= previous.applies_from_season):
                    raise CommandError("invalid_seasons", "A new version must start after the earlier version's first season.")
                if previous.contains(first):
                    original.update(applies_through_season=first-1, revision=original["revision"]+1)
                    repository.update_set(connection, original)
                    repository.record_revision(connection, original, "split", actor)
        if item["enabled"] and item["scope"] == StandardScope.CLUB:
            applicability = StandardApplicability.from_value(item)
            lineage = item.get("replaces_standard_set_id") or item["standard_set_id"]
            for other in list_standard_sets(connection):
                if (other["enabled"] and other["scope"] == StandardScope.CLUB and other["standard_set_id"] != item["standard_set_id"]
                        and (other.get("replaces_standard_set_id") or other["standard_set_id"]) == lineage
                        and applicability.overlaps(StandardApplicability.from_value(other))):
                    raise CommandError("overlapping_seasons", f"These seasons overlap {other['name']} ({other['applicability_label']}). Choose a separate range or edit that version.", 409)
        existed = bool(item["revision"])
        item["revision"] += 1
        (repository.update_set if existed else repository.insert_set)(connection, item)
        if action == "save":
            repository.replace_tables(connection, item["standard_set_id"], tables)
            item["tables"] = tables
        repository.record_revision(connection, item, action, actor)
        return {key: item[key] for key in ("standard_set_id", "name", "enabled", "removed", "revision", "applies_from_season", "applies_through_season")}


def _effective_standard_rows(connection, reference_rows, event_catalog):
    sets = {
        item["standard_set_id"]: item
        for item in list_standard_sets(connection)
        if item["enabled"]
    }
    sources = {source for item in sets.values() for source in item.get("sources", [])}
    replacement_ids = {
        item["replaces_standard_set_id"] for item in sets.values()
        if not item["reference_source"] and item.get("replaces_standard_set_id")
    }
    reference_series = {}
    if replacement_ids:
        series_keys = {reference_key(row): standard_series_key(row) for row in reference_rows}
        reference_series = {stable_public_id("standard", key): series for key, series in series_keys.items()}
        if replacement_ids - reference_series.keys():
            from swimresults.results.standards.history import published_editions

            archived_series = {
                reference_key(row): row["_series"]
                for _, dimensions in published_editions()
                for values in dimensions.values() for row in values
            }
            for key, series in archived_series.items():
                reference_series.setdefault(stable_public_id("standard", key), series)
    rows = [{**row, "_series": standard_series_key(row)}
            for row in reference_rows if row["source"] in sources]
    for tab in repository.standard_tables(connection):
        item = sets.get(tab["standard_set_id"])
        if item is None or item["reference_source"]:
            continue
        try:
            tables = validate_standard_tables(
                [{**tab, "rows": json.loads(tab["rows_json"])}],
                event_catalog=event_catalog,
            )
        except (CommandError, ValueError, TypeError):
            continue
        for achievement in tables[0]["rows"]:
            for event, time in achievement["times"].items():
                rows.append(
                    {
                        "family": "illinois"
                        if achievement.get("meet_level")
                        else "national",
                        "meet_level": achievement.get("meet_level"),
                        "custom": True,
                        **{key: item.get(key) for key in ("applies_from_season", "applies_through_season")},
                        "_version": {key: item.get(key) for key in ("standard_set_id", "name", "revision", "applies_from_season", "applies_through_season")},
                        "_replaces": (reference_series[item["replaces_standard_set_id"]],) if item.get("replaces_standard_set_id") in reference_series else (),
                        "source": item["standard_set_id"],
                        "source_name": item["name"],
                        "age_group": "9&U"
                        if achievement.get("meet_level")
                        and tab["age_group"] == "9 & under"
                        else tab["age_group"],
                        "gender": standards_gender(tab["gender"]),
                        "course": tab["course"],
                        "event": event,
                        "standard": achievement["label"],
                        "appearance": AchievementAppearance.from_value(
                            achievement.get("appearance"), achievement["label"]
                        ).as_dict(),
                        "time": time,
                        "seconds": parse_swim_time_text(time),
                    }
                )
    return rows


def rows_for_season(rows, season_id):
    from swimresults.shared.standard_applicability import StandardApplicability

    selected = [row for row in rows if StandardApplicability.from_value(row).contains(season_id)]
    replacements = {source for row in selected for source in row.get("_replaces", ())}
    return [row for row in selected if row.get("custom") or row.get("_series") not in replacements]
