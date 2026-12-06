from typing import Any
from swimresults.shared.time_utils import (
    standards_gender,
    illinois_age_label,
    age_group_for_age,
    standards_event_name,
)
from swimresults.results.standards.loader import (
    load_illinois_standards,
)
from swimresults.results.standards.service import standard_candidates


def _national_standards_for(
    age: int | None,
    gender: str,
    event_name: str,
    course_label: str,
) -> list[dict[str, Any]]:
    if age is None:
        return []
    gender_value = standards_gender(gender)
    if gender_value is None:
        return []
    rows = standard_candidates(age, gender, event_name, course_label)
    return [
        {
            "label": str(row["label"]),
            "seconds": float(row["seconds"]),
            "time": str(row["time"]),
            "appearance": row["appearance"],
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
        return {
            "regional": None,
            "age_group": None,
            "senior": [],
            "illinois_age_label": label,
        }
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
                    "label": f"{level_label.split(' ', 1)[0]} {cut['label']}",
                    "css_class": css_class,
                    "seconds": float(cut["seconds"]),
                    "time": str(cut["time"]),
                    "appearance": cut["appearance"].copy(),
                }
                for meet_level, level_label, css_class in senior_levels
                if (
                    cut := lookup.get(
                        (label, gender_value, event_name, course_label, meet_level)
                    )
                )
            ],
        }
    regional = lookup.get((label, gender_value, event_name, course_label, "regional"))
    age_group_cut = lookup.get(
        (label, gender_value, event_name, course_label, "age_group_champs")
    )
    return {
        "illinois_age_label": label,
        "regional": (
            {
                "seconds": float(regional["seconds"]),
                "time": str(regional["time"]),
                "appearance": regional["appearance"].copy(),
                "label": regional["label"],
            }
            if regional
            else None
        ),
        "age_group": (
            {
                "seconds": float(age_group_cut["seconds"]),
                "time": str(age_group_cut["time"]),
                "appearance": age_group_cut["appearance"].copy(),
                "label": age_group_cut["label"],
            }
            if age_group_cut
            else None
        ),
        "senior": [],
    }


def build_history_projection(
    detail: dict[str, Any], *, event_name: str = "", course: str = ""
) -> dict[str, Any]:
    original = detail["swimmer"]
    age = original.get("standards_age", original.get("swimmer_age"))
    swimmer = {
        key: original[key] for key in ("swimmer_id", "name", "gender", "swimmer_age")
    }
    swimmer["age_group"] = age_group_for_age(age)
    for key in ("current_groups", "age_group_metadata", "age_basis", "age_cutoff_date"):
        if key in original:
            swimmer[key] = original[key]
    canonical = {"M": "S", "S": "S", "Y": "Y", "L": "L"}
    labels = {"Y": "SCY", "S": "SCM", "L": "LCM"}
    grouped = {}
    for row in detail["results"]:
        selected_course = canonical.get(row.get("event_course"))
        if selected_course and row.get("event_name"):
            grouped.setdefault((row["event_name"], selected_course), []).append(row)
    catalog = []
    for (event, selected_course), rows in sorted(grouped.items()):
        times = [
            r["time_seconds"]
            for r in rows
            if r.get("time_seconds") is not None and r["time_seconds"] > 0
        ]
        catalog.append(
            {
                "event_name": event,
                "course": selected_course,
                "course_label": labels[selected_course],
                "swim_count": len(rows),
                "pb_seconds": min(times) if times else None,
            }
        )
    payload = {
        "swimmer": swimmer,
        "available_events": catalog,
        "selection": None,
        "swims": [],
        "national_standards": [],
        "illinois_cuts": None,
    }
    if not catalog:
        return payload
    selected = next(
        (
            event
            for event in catalog
            if event["event_name"] == event_name
            and event["course"] == canonical.get(course, course)
        ),
        None,
    )
    if selected is None:
        selected = max(
            catalog,
            key=lambda event: (
                event["swim_count"],
                -ord(event["event_name"][:1] or "Z"),
            ),
        )
    rows = grouped[(selected["event_name"], selected["course"])]
    rows = sorted(
        (
            row
            for row in rows
            if row.get("time_seconds") is not None and row["time_seconds"] > 0
        ),
        key=lambda r: (
            r.get("meet_date") or "",
            r["meet_id"],
            {"Prelims": 0, "Swim-off": 1, "Finals": 2}.get(r.get("round_name"), 3),
            r["time_seconds"],
        ),
    )
    payload["swims"] = [
        {
            **{
                key: row.get(key)
                for key in (
                    "meet_id",
                    "meet_name",
                    "meet_date",
                    "season_id",
                    "round_name",
                    "place_text",
                    "flags",
                    "time_seconds",
                    "time_text",
                    "swimmer_age",
                    "standard_label",
                    "standard_class",
                    "standard_appearance",
                    "standards_basis",
                    "regional_qualified",
                    "age_group_qualified",
                    "senior_cuts",
                )
            },
            "age_group": row.get("history_age_group"),
        }
        for row in rows
    ]
    payload.update(
        selection={
            key: selected[key] for key in ("event_name", "course", "course_label")
        },
        national_standards=_national_standards_for(
            age,
            swimmer["gender"],
            standards_event_name(rows[0]) if rows else "",
            selected["course_label"],
        ),
        illinois_cuts=_illinois_cuts_for(
            age,
            swimmer["gender"],
            standards_event_name(rows[0]) if rows else "",
            selected["course_label"],
        ),
    )
    return payload
