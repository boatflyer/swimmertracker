from __future__ import annotations

from typing import Any, Callable

from shared.name_utils import person_name_sort_key
from shared.time_utils import event_age_bounds, event_age_matches_groups


def _eligible_meet_keys(
    athletes: list[dict[str, Any]],
    *,
    age_groups: tuple[str, ...] = (),
    ages: tuple[int, ...] = (),
) -> set[str]:
    meet_rows: dict[str, list[dict[str, Any]]] = {}
    for athlete in athletes:
        for meet in list(athlete.get("meets") or []):
            meet_rows.setdefault(str(meet.get("meet_key") or ""), []).append(meet)
    included: set[str] = set()
    for meet_key, rows in meet_rows.items():
        event_ages = {
            str(event_age)
            for row in rows
            for event_age in list(row.get("eligible_event_ages") or [])
            if event_age_bounds(str(event_age)) is not None
        }
        if event_ages:
            bounds = [value for event_age in event_ages if (value := event_age_bounds(event_age)) is not None]
            if ages and any(minimum <= age <= maximum for minimum, maximum in bounds for age in ages):
                included.add(meet_key)
            elif age_groups and any(event_age_matches_groups(event_age, age_groups) for event_age in event_ages):
                included.add(meet_key)
        elif any(row.get("participated") for row in rows):
            included.add(meet_key)
    return included


def _filter_meets(athletes: list[dict[str, Any]], included_meet_keys: set[str]) -> list[dict[str, Any]]:
    return [
        {
            **athlete,
            "meets": [
                meet
                for meet in list(athlete.get("meets") or [])
                if str(meet.get("meet_key") or "") in included_meet_keys
            ],
        }
        for athlete in athletes
    ]


def filter_meets_for_age_groups(
    athletes: list[dict[str, Any]],
    age_groups: tuple[str, ...],
) -> list[dict[str, Any]]:
    return _filter_meets(athletes, _eligible_meet_keys(athletes, age_groups=age_groups))


def filter_meets_for_ages(
    athletes: list[dict[str, Any]],
    ages: tuple[int, ...],
) -> list[dict[str, Any]]:
    return _filter_meets(athletes, _eligible_meet_keys(athletes, ages=ages))


def build_athletes_payload(
    *,
    result_rows: list[dict[str, Any]],
    previous_best_rows: list[dict[str, Any]],
    roster_rows: list[dict[str, Any]],
    planned_meets: list[dict[str, Any]],
    planned_entries: list[dict[str, Any]],
    meet_eligibilities: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
    columns: list[str],
    gender: str,
    age_group_for_age_fn: Callable[[int | None], str | None],
    standards_event_name_fn: Callable[[dict[str, Any]], str | None],
    spreadsheet_cell_payload_fn: Callable[[dict[str, Any], str], dict[str, Any]],
) -> list[dict[str, Any]]:
    athletes: dict[int, dict[str, Any]] = {}
    season_meets: dict[str, dict[str, Any]] = {}
    column_set = set(columns)

    def standards_age(row: dict[str, Any]) -> int | None:
        return row.get("group_age") if row.get("group_age") is not None else row.get("current_swimmer_age")

    if planned_meets:
        for row in roster_rows:
            current_age = row.get("current_swimmer_age")
            athletes[int(row["swimmer_id"])] = {
                "swimmer_id": int(row["swimmer_id"]),
                "name": row["name"],
                "swimmer_age": current_age,
                "current_swimmer_age": current_age,
                "illinois_ages": set(),
                "age_group": age_group_for_age_fn(standards_age(row)),
                "current_groups": list(row.get("current_groups") or []),
                "group_age": row.get("group_age"),
                "group_basis_date": row.get("group_basis_date"),
                "group_basis_kind": row.get("group_basis_kind"),
                "group_basis_source": row.get("group_basis_source"),
                "previous_best": {},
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
            "eligible_event_ages": set(),
        }

    for row in meet_eligibilities:
        planned_meet_id = row.get("planned_meet_id")
        meet_key = f"planned:{int(planned_meet_id)}" if planned_meet_id is not None else f"result:{int(row['meet_id'])}"
        meet = season_meets.setdefault(meet_key, {
            "meet_key": meet_key,
            "meet_id": row.get("meet_id"),
            "planned_meet_id": int(planned_meet_id) if planned_meet_id is not None else None,
            "meet_name": row.get("meet_name"),
            "meet_date": row.get("meet_date"),
            "is_planned": planned_meet_id is not None,
            "eligible_event_ages": set(),
        })
        if row.get("event_age"):
            meet["eligible_event_ages"].add(str(row["event_age"]))

    for row in previous_best_rows:
        current_age_group = age_group_for_age_fn(standards_age(row))
        athlete = athletes.setdefault(
            int(row["swimmer_id"]),
            {
                "swimmer_id": int(row["swimmer_id"]),
                "name": row["name"],
                "swimmer_age": row.get("current_swimmer_age") or row.get("swimmer_age"),
                "current_swimmer_age": row.get("current_swimmer_age"),
                "illinois_ages": set(),
                "age_group": current_age_group,
                "current_groups": list(row.get("current_groups") or []),
                "group_age": row.get("group_age"),
                "group_basis_date": row.get("group_basis_date"),
                "group_basis_kind": row.get("group_basis_kind"),
                "group_basis_source": row.get("group_basis_source"),
                "previous_best": {},
                "meets": {},
                "participated_meet_keys": set(),
            },
        )
        event = standards_event_name_fn(row)
        if event in column_set:
            athlete["previous_best"][event] = spreadsheet_cell_payload_fn(row, gender)

    for row in result_rows:
        current_age_group = age_group_for_age_fn(standards_age(row))

        athlete = athletes.setdefault(
            row["swimmer_id"],
            {
                "swimmer_id": row["swimmer_id"],
                "name": row["name"],
                "swimmer_age": row.get("current_swimmer_age") or row.get("swimmer_age"),
                "current_swimmer_age": row.get("current_swimmer_age"),
                "illinois_ages": set(),
                "age_group": current_age_group,
                "current_groups": list(row.get("current_groups") or []),
                "group_age": row.get("group_age"),
                "group_basis_date": row.get("group_basis_date"),
                "group_basis_kind": row.get("group_basis_kind"),
                "group_basis_source": row.get("group_basis_source"),
                "previous_best": {},
                "meets": {},
                "participated_meet_keys": set(),
            },
        )
        if athlete["swimmer_age"] is None:
            athlete["swimmer_age"] = row.get("current_swimmer_age") or row.get("swimmer_age")
        if not athlete.get("current_groups"):
            athlete["current_groups"] = list(row.get("current_groups") or [])
        if athlete.get("group_age") is None:
            athlete["group_age"] = row.get("group_age")
        for key in ("group_basis_date", "group_basis_kind", "group_basis_source"):
            if athlete.get(key) is None:
                athlete[key] = row.get(key)
        if row.get("swimmer_age") is not None:
            athlete["illinois_ages"].add(row["swimmer_age"])
        planned_meet_id = row.get("planned_meet_id")
        meet_key = f"planned:{int(planned_meet_id)}" if planned_meet_id is not None else f"result:{int(row['meet_id'])}"
        athlete["participated_meet_keys"].add(meet_key)
        meet_meta = season_meets.setdefault(meet_key, {
            "meet_key": meet_key,
            "meet_id": row["meet_id"],
            "planned_meet_id": int(planned_meet_id) if planned_meet_id is not None else None,
            "meet_name": row["meet_name"],
            "meet_date": row["meet_date"],
            "is_planned": planned_meet_id is not None,
            "eligible_event_ages": set(),
        })
        if row.get("event_age"):
            meet_meta["eligible_event_ages"].add(str(row["event_age"]))

        event = standards_event_name_fn(row)
        if event not in column_set:
            continue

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
            new_seconds = row.get("time_seconds")
            existing_seconds = existing_meet_value.get("time_seconds")
            if new_seconds is not None and (existing_seconds is None or new_seconds < existing_seconds):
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
            public_meet = {
                **meet,
                "eligible_event_ages": sorted(meet.get("eligible_event_ages") or []),
            }
            athlete_meet = athlete["meets"].get(
                meet["meet_key"],
                {
                    **public_meet,
                    "cells": {},
                    "participated": False,
                },
            )
            athlete_meet.update({
                "eligible_event_ages": public_meet["eligible_event_ages"],
            })
            athlete_meet["participated"] = meet["meet_key"] in athlete["participated_meet_keys"]
            athlete_meets.append(athlete_meet)
        if athlete["previous_best"] or athlete_meets:
            athlete_rows.append(
                {
                    "swimmer_id": athlete["swimmer_id"],
                    "name": athlete["name"],
                    "swimmer_age": athlete["swimmer_age"],
                    "current_swimmer_age": athlete["current_swimmer_age"],
                    "illinois_ages": sorted(athlete["illinois_ages"]),
                    "age_group": athlete["age_group"],
                    "current_groups": athlete["current_groups"],
                    "group_age": athlete["group_age"],
                    "group_basis_date": athlete["group_basis_date"],
                    "group_basis_kind": athlete["group_basis_kind"],
                    "group_basis_source": athlete["group_basis_source"],
                    "previous_best": athlete["previous_best"],
                    "meets": athlete_meets,
                }
            )
    athlete_rows.sort(key=lambda athlete: person_name_sort_key(athlete["name"]))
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
        age = athlete.get("group_age")
        if age is None:
            current_age = athlete.get("current_swimmer_age")
            age = current_age if current_age is not None else athlete.get("swimmer_age")
        if age is not None and illinois_age_label_fn(age) is not None:
            distinct_ages.add(age)

    top_cut_rows: list[dict[str, Any]] = []
    seen_cut_rows: set[tuple[str, str]] = set()
    for age in sorted(distinct_ages):
        age_label = illinois_age_label_fn(age)
        if age_label is None:
            continue
        for row in spreadsheet_cut_rows_fn(age, gender, columns):
            cut_level = str(row.get("meet_level") or row.get("label") or row.get("style") or "")
            dedupe_key = (age_label, cut_level)
            if dedupe_key in seen_cut_rows:
                continue
            seen_cut_rows.add(dedupe_key)
            top_cut_rows.append(
                {
                    "label": f"{row['label']} {age_label}",
                    "style": row["style"],
                    "season": row.get("season", ""),
                    "meet_level": row.get("meet_level", ""),
                    "cells": row["cells"],
                }
            )
    return top_cut_rows
