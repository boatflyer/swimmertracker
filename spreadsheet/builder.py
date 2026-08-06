from __future__ import annotations

from typing import Any, Callable


def build_athletes_payload(
    *,
    filtered_rows: list[dict[str, Any]],
    roster_rows: list[dict[str, Any]],
    planned_meets: list[dict[str, Any]],
    planned_entries: list[dict[str, Any]],
    columns: list[str],
    gender: str,
    age_group_for_age_fn: Callable[[int | None], str | None],
    standards_event_name_fn: Callable[[dict[str, Any]], str | None],
    spreadsheet_cell_payload_fn: Callable[[dict[str, Any], str], dict[str, Any]],
    spreadsheet_course_codes: tuple[str, ...],
) -> list[dict[str, Any]]:
    athletes: dict[int, dict[str, Any]] = {}
    season_meets: dict[str, dict[str, Any]] = {}
    column_set = set(columns)

    if planned_meets:
        for row in roster_rows:
            current_age = row.get("current_swimmer_age")
            athletes[int(row["swimmer_id"])] = {
                "swimmer_id": int(row["swimmer_id"]),
                "name": row["name"],
                "swimmer_age": current_age,
                "current_swimmer_age": current_age,
                "illinois_ages": set(),
                "age_group": age_group_for_age_fn(current_age),
                "season_best": {},
                "meets": {},
                "participated_meet_keys": set(),
            }

    for meet in planned_meets:
        meet_key = f"planned:{int(meet['planned_meet_id'])}"
        season_meets[meet_key] = {
            "meet_key": meet_key,
            "meet_id": None,
            "planned_meet_id": int(meet["planned_meet_id"]),
            "meet_name": meet.get("meet_name"),
            "meet_date": meet.get("meet_date"),
            "is_planned": True,
        }

    for row in filtered_rows:
        current_age_group = age_group_for_age_fn(row.get("current_swimmer_age"))

        athlete = athletes.setdefault(
            row["swimmer_id"],
            {
                "swimmer_id": row["swimmer_id"],
                "name": row["name"],
                "swimmer_age": row.get("current_swimmer_age") or row.get("swimmer_age"),
                "current_swimmer_age": row.get("current_swimmer_age"),
                "illinois_ages": set(),
                "age_group": current_age_group,
                "season_best": {},
                "meets": {},
                "participated_meet_keys": set(),
            },
        )
        if athlete["swimmer_age"] is None:
            athlete["swimmer_age"] = row.get("current_swimmer_age") or row.get("swimmer_age")
        if row.get("swimmer_age") is not None:
            athlete["illinois_ages"].add(row["swimmer_age"])
        planned_meet_id = row.get("planned_meet_id")
        meet_key = f"planned:{int(planned_meet_id)}" if planned_meet_id is not None else f"result:{int(row['meet_id'])}"
        athlete["participated_meet_keys"].add(meet_key)
        season_meets.setdefault(meet_key, {
            "meet_key": meet_key,
            "meet_id": row["meet_id"],
            "planned_meet_id": int(planned_meet_id) if planned_meet_id is not None else None,
            "meet_name": row["meet_name"],
            "meet_date": row["meet_date"],
            "is_planned": planned_meet_id is not None,
        })

        if row.get("event_course") not in spreadsheet_course_codes:
            continue
        event = standards_event_name_fn(row)
        if event not in column_set:
            continue

        existing_best = athlete["season_best"].get(event)
        if existing_best is None or (
            row["time_seconds"] is not None
            and existing_best["time_seconds"] is not None
            and row["time_seconds"] < existing_best["time_seconds"]
        ):
            athlete["season_best"][event] = spreadsheet_cell_payload_fn(row, gender)

        meet = athlete["meets"].setdefault(
            meet_key,
            {
                "meet_key": meet_key,
                "meet_id": row["meet_id"],
                "planned_meet_id": int(planned_meet_id) if planned_meet_id is not None else None,
                "meet_name": row["meet_name"],
                "meet_date": row["meet_date"],
                "cells": {},
                "participated": True,
                "is_planned": planned_meet_id is not None,
            },
        )
        new_payload = spreadsheet_cell_payload_fn(row, gender)
        round_entry = {
            "round_name": new_payload.get("round_name"),
            "time_text": new_payload.get("time_text"),
            "time_seconds": new_payload.get("time_seconds"),
        }
        existing_meet_value = meet["cells"].get(event)
        if existing_meet_value is None:
            new_payload["rounds"] = [round_entry]
            meet["cells"][event] = new_payload
        else:
            existing_rounds = list(existing_meet_value.get("rounds") or [])
            existing_rounds.append(round_entry)
            if (
                row["time_seconds"] is not None
                and existing_meet_value["time_seconds"] is not None
                and row["time_seconds"] < existing_meet_value["time_seconds"]
            ):
                new_payload["rounds"] = existing_rounds
                meet["cells"][event] = new_payload
            else:
                existing_meet_value["rounds"] = existing_rounds

    for entry in planned_entries:
        swimmer_id = int(entry["swimmer_id"])
        athlete = athletes.get(swimmer_id)
        event_key = str(entry["event_key"])
        if athlete is None or event_key not in column_set:
            continue
        meet_key = f"planned:{int(entry['planned_meet_id'])}"
        meet_meta = season_meets.get(meet_key)
        if meet_meta is None:
            continue
        athlete["participated_meet_keys"].add(meet_key)
        meet = athlete["meets"].setdefault(
            meet_key,
            {**meet_meta, "cells": {}, "participated": True},
        )
        meet["cells"].setdefault(
            event_key,
            {
                "entry_status": "entered",
                "planned_meet_id": int(entry["planned_meet_id"]),
                "event_key": event_key,
                "time_text": "X",
                "time_seconds": None,
            },
        )

    sorted_season_meets = sorted(season_meets.values(), key=lambda meet: (meet["meet_date"] or "", meet["meet_name"] or ""))
    athlete_rows: list[dict[str, Any]] = []
    for athlete in athletes.values():
        athlete_meets: list[dict[str, Any]] = []
        for meet in sorted_season_meets:
            athlete_meet = athlete["meets"].get(
                meet["meet_key"],
                {
                    **meet,
                    "cells": {},
                    "participated": False,
                },
            )
            athlete_meet["participated"] = meet["meet_key"] in athlete["participated_meet_keys"]
            athlete_meets.append(athlete_meet)
        if athlete["season_best"] or athlete_meets:
            athlete_rows.append(
                {
                    "swimmer_id": athlete["swimmer_id"],
                    "name": athlete["name"],
                    "swimmer_age": athlete["swimmer_age"],
                    "current_swimmer_age": athlete["current_swimmer_age"],
                    "illinois_ages": sorted(athlete["illinois_ages"]),
                    "age_group": athlete["age_group"],
                    "season_best": athlete["season_best"],
                    "meets": athlete_meets,
                }
            )
    athlete_rows.sort(key=lambda athlete: athlete["name"])
    return athlete_rows


def build_top_cut_rows(
    *,
    athletes: list[dict[str, Any]],
    gender: str,
    columns: list[str],
    illinois_age_label_fn: Callable[[int | None], str | None],
    spreadsheet_cut_rows_fn: Callable[[int | None, str, list[str]], list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    distinct_ages: set[int] = set()
    for athlete in athletes:
        current_age = athlete.get("current_swimmer_age")
        age = current_age if current_age is not None else athlete.get("swimmer_age")
        if age is not None and illinois_age_label_fn(age) is not None:
            distinct_ages.add(age)

    top_cut_rows: list[dict[str, Any]] = []
    for age in sorted(distinct_ages):
        age_label = illinois_age_label_fn(age)
        if age_label is None:
            continue
        for row in spreadsheet_cut_rows_fn(age, gender, columns):
            top_cut_rows.append(
                {
                    "label": f"{row['label']} {age_label}",
                    "style": row["style"],
                    "season": row.get("season", ""),
                    "cells": row["cells"],
                }
            )
    return top_cut_rows
