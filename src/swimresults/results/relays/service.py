from __future__ import annotations
from swimresults.shared.ages import assignment_metadata

from datetime import date
import itertools
import sqlite3
from typing import Any

from swimresults.shared.championship_calendar import contexts_for_age_groups
from swimresults.results.relays.repository import fetch_relay_rows
from swimresults.results.relays.models import (
    RelayLeg,
    RelayLineup,
    RelayResult,
    RelayType,
)
from swimresults.shared.constants import (
    SPREADSHEET_COURSE_ALIASES,
    SPREADSHEET_COURSE_LABELS,
)
from swimresults.shared.season import current_course_season


RELAY_DEFINITIONS: dict[RelayType, dict[str, Any]] = {
    "200_free": {"label": "4x50 Free Relay", "distance": 50, "kind": "free"},
    "400_free": {"label": "4x100 Free Relay", "distance": 100, "kind": "free"},
    "800_free": {"label": "4x200 Free Relay", "distance": 200, "kind": "free"},
    "200_medley": {"label": "4x50 Medley Relay", "distance": 50, "kind": "medley"},
    "400_medley": {"label": "4x100 Medley Relay", "distance": 100, "kind": "medley"},
}

STROKE_TO_EVENT = {"Back": "2", "Breast": "3", "Fly": "4", "Free": "1"}
MEDLEY_STROKES = ["Back", "Breast", "Fly", "Free"]
RELAY_START_SAVINGS_SECONDS = 0.5
FREE_LEG_ORDER = [1, 2, 3, 0]


def _format_seconds(seconds: float | None) -> str | None:
    if seconds is None:
        return None
    minutes = int(seconds // 60)
    remaining = seconds - (minutes * 60)
    if minutes > 0:
        return f"{minutes}:{remaining:05.2f}"
    return f"{remaining:.2f}"


def _expected_relay_split(
    raw_seconds: float | None, *, lead_off: bool = False
) -> float | None:
    if raw_seconds is None:
        return None
    if lead_off:
        return raw_seconds
    return max(raw_seconds - RELAY_START_SAVINGS_SECONDS, 0.0)


def _build_leg(
    stroke: str,
    swimmer_id: int | None,
    swimmer: str | None,
    raw_seconds: float | None,
    meet_name: str | None,
    *,
    lead_off: bool = False,
) -> RelayLeg:
    expected_seconds = _expected_relay_split(raw_seconds, lead_off=lead_off)
    return {
        "stroke": stroke,
        "swimmer_id": swimmer_id,
        "swimmer": swimmer,
        "time_seconds": round(expected_seconds, 2)
        if expected_seconds is not None
        else None,
        "time_display": _format_seconds(expected_seconds),
        "meet_name": meet_name,
    }


def _relay_lineup_from_legs(legs: list[RelayLeg]) -> RelayLineup:
    if len(legs) != 4 or any(leg["time_seconds"] is None for leg in legs):
        return {
            "total_seconds": None,
            "total_display": None,
            "legs": legs,
        }
    total_seconds = sum(
        leg["time_seconds"] or 0 for leg in legs if leg["time_seconds"] is not None
    )
    return {
        "total_seconds": round(total_seconds, 2) if total_seconds > 0 else None,
        "total_display": _format_seconds(total_seconds) if total_seconds > 0 else None,
        "legs": legs,
    }


def _build_swimmer_entries(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    swimmers: dict[int, dict[str, Any]] = {}
    stroke_lookup = {value: key for key, value in STROKE_TO_EVENT.items()}
    for row in rows:
        swimmer_id = int(row["swimmer_id"])
        swimmers.setdefault(
            swimmer_id,
            {
                "swimmer_id": swimmer_id,
                "name": row.get("name") or "Unknown",
                "times": {},
                "current_groups": list(row.get("current_groups") or []),
                "group_age": row.get("group_age"),
                "group_basis_date": row.get("group_basis_date"),
                "group_basis_kind": row.get("group_basis_kind"),
                "group_basis_source": row.get("group_basis_source"),
            },
        )
        stroke_name = stroke_lookup.get(str(row.get("event_stroke") or ""))
        if not stroke_name:
            continue
        time_seconds = float(row["time_seconds"])
        existing = swimmers[swimmer_id]["times"].get(stroke_name)
        if existing is None or time_seconds < existing["time_seconds"]:
            swimmers[swimmer_id]["times"][stroke_name] = {
                "time_seconds": time_seconds,
                "time_display": _format_seconds(time_seconds)
                or str(row.get("time_text") or ""),
                "meet_name": row.get("meet_name") or "Unknown meet",
            }
    return swimmers


def _available_swimmers(
    swimmers: dict[int, dict[str, Any]],
) -> list[dict[str, float | str | int | None]]:
    rows: list[dict[str, float | str | int | None]] = []
    for swimmer in sorted(swimmers.values(), key=lambda item: str(item["name"])):
        times = swimmer["times"]
        rows.append(
            {
                "swimmer_id": int(swimmer["swimmer_id"]),
                "name": str(swimmer["name"]),
                "back": times.get("Back", {}).get("time_seconds"),
                "breast": times.get("Breast", {}).get("time_seconds"),
                "fly": times.get("Fly", {}).get("time_seconds"),
                "free": times.get("Free", {}).get("time_seconds"),
                "current_groups": list(swimmer.get("current_groups") or []),
                "group_age": swimmer.get("group_age"),
                "group_basis_date": swimmer.get("group_basis_date"),
                "group_basis_kind": swimmer.get("group_basis_kind"),
                "group_basis_source": swimmer.get("group_basis_source"),
            }
        )
    return rows


def _ordered_free_swimmers(swimmers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if len(swimmers) < 4:
        return swimmers
    return [swimmers[index] for index in FREE_LEG_ORDER if index < len(swimmers)]


def _free_lineups(
    swimmers: dict[int, dict[str, Any]],
) -> tuple[RelayLineup, list[RelayLineup], str | None]:
    candidates = [
        swimmer
        for swimmer in swimmers.values()
        if swimmer["times"].get("Free") is not None
    ]
    candidates.sort(key=lambda swimmer: float(swimmer["times"]["Free"]["time_seconds"]))

    if len(candidates) < 4:
        warning = "A complete free-relay lineup is not available yet. Recorded swimmers are shown below."
        partial_legs: list[RelayLeg] = []
        for index, swimmer in enumerate(_ordered_free_swimmers(candidates[:4])):
            free_time = swimmer["times"]["Free"]
            partial_legs.append(
                _build_leg(
                    "Free",
                    int(swimmer["swimmer_id"]),
                    str(swimmer["name"]),
                    float(free_time["time_seconds"]),
                    str(free_time["meet_name"]),
                    lead_off=index == 0,
                )
            )
        while len(partial_legs) < 4:
            partial_legs.append(
                _build_leg(
                    "Free", None, None, None, None, lead_off=len(partial_legs) == 0
                )
            )
        return _relay_lineup_from_legs(partial_legs), [], warning

    # Freestyle alternates are generated from a small top pool to keep response time predictable.
    top_pool = candidates[:6]
    lineups: list[RelayLineup] = []
    seen_signatures: set[tuple[int, ...]] = set()
    for combo in itertools.combinations(top_pool, 4):
        ordered_swimmers = _ordered_free_swimmers(
            sorted(combo, key=lambda item: float(item["times"]["Free"]["time_seconds"]))
        )
        signature = tuple(int(swimmer["swimmer_id"]) for swimmer in ordered_swimmers)
        if signature in seen_signatures:
            continue
        seen_signatures.add(signature)

        legs: list[RelayLeg] = []
        for index, swimmer in enumerate(ordered_swimmers):
            free_time = swimmer["times"]["Free"]
            legs.append(
                _build_leg(
                    "Free",
                    int(swimmer["swimmer_id"]),
                    str(swimmer["name"]),
                    float(free_time["time_seconds"]),
                    str(free_time["meet_name"]),
                    lead_off=index == 0,
                )
            )
        lineups.append(_relay_lineup_from_legs(legs))

    lineups.sort(key=lambda lineup: float(lineup["total_seconds"] or 0))
    optimal = lineups[0]
    alternates = lineups[1:3]
    return optimal, alternates, None


def _medley_lineups(
    swimmers: dict[int, dict[str, Any]],
) -> tuple[RelayLineup, list[RelayLineup], str | None]:
    swimmers_with_any = [swimmer for swimmer in swimmers.values() if swimmer["times"]]
    if len(swimmers_with_any) < 4:
        warning = "A complete medley lineup is not available yet. Recorded swimmers are shown below."
        return _build_partial_medley(swimmers), [], warning

    candidates_by_stroke: dict[str, list[dict[str, Any]]] = {}
    for stroke in MEDLEY_STROKES:
        candidates = [
            swimmer
            for swimmer in swimmers.values()
            if swimmer["times"].get(stroke) is not None
        ]
        candidates.sort(
            key=lambda swimmer: float(swimmer["times"][stroke]["time_seconds"])
        )
        candidates_by_stroke[stroke] = candidates[:4]

    if any(len(candidates_by_stroke[stroke]) == 0 for stroke in MEDLEY_STROKES):
        warning = "A complete medley lineup is not available for these choices yet. Recorded swimmers are shown below."
        return _build_partial_medley(swimmers), [], warning

    # Evaluate at most 4^4 = 256 assignments from stroke-specific top candidates.
    permutations: list[
        tuple[
            float, tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]
        ]
    ] = []
    for assignment in itertools.product(
        *(candidates_by_stroke[stroke] for stroke in MEDLEY_STROKES)
    ):
        swimmer_ids = [int(swimmer["swimmer_id"]) for swimmer in assignment]
        if len(set(swimmer_ids)) < 4:
            continue
        total = 0.0
        for stroke, swimmer in zip(MEDLEY_STROKES, assignment, strict=False):
            raw_seconds = float(swimmer["times"][stroke]["time_seconds"])
            total += (
                _expected_relay_split(raw_seconds, lead_off=stroke == MEDLEY_STROKES[0])
                or 0.0
            )
        permutations.append((total, assignment))

    if not permutations:
        warning = "A complete medley lineup is not available for these choices yet. Recorded swimmers are shown below."
        return _build_partial_medley(swimmers), [], warning

    permutations.sort(key=lambda item: item[0])

    unique_assignments: list[
        tuple[
            float, tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]
        ]
    ] = []
    seen_signatures: set[tuple[int, ...]] = set()
    for total, assignment in permutations:
        signature = tuple(int(swimmer["swimmer_id"]) for swimmer in assignment)
        if signature in seen_signatures:
            continue
        seen_signatures.add(signature)
        unique_assignments.append((total, assignment))
        if len(unique_assignments) >= 3:
            break

    def serialize_assignment(
        item: tuple[
            float, tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]
        ],
    ) -> RelayLineup:
        _, assignment = item
        legs: list[RelayLeg] = []
        for index, (stroke, swimmer) in enumerate(
            zip(MEDLEY_STROKES, assignment, strict=False)
        ):
            stroke_time = swimmer["times"][stroke]
            legs.append(
                _build_leg(
                    stroke,
                    int(swimmer["swimmer_id"]),
                    str(swimmer["name"]),
                    float(stroke_time["time_seconds"]),
                    str(stroke_time["meet_name"]),
                    lead_off=index == 0,
                )
            )
        return _relay_lineup_from_legs(legs)

    lineups = [serialize_assignment(item) for item in unique_assignments]
    optimal = lineups[0]
    alternates = lineups[1:3]
    return optimal, alternates, None


def _build_partial_medley(swimmers: dict[int, dict[str, Any]]) -> RelayLineup:
    used: set[int] = set()
    legs: list[RelayLeg] = []
    for index, stroke in enumerate(MEDLEY_STROKES):
        candidates = [
            swimmer
            for swimmer in swimmers.values()
            if swimmer["times"].get(stroke) is not None
            and int(swimmer["swimmer_id"]) not in used
        ]
        candidates.sort(
            key=lambda swimmer: float(swimmer["times"][stroke]["time_seconds"])
        )
        if not candidates:
            legs.append(_build_leg(stroke, None, None, None, None, lead_off=index == 0))
            continue
        swimmer = candidates[0]
        used.add(int(swimmer["swimmer_id"]))
        stroke_time = swimmer["times"][stroke]
        legs.append(
            _build_leg(
                stroke,
                int(swimmer["swimmer_id"]),
                str(swimmer["name"]),
                float(stroke_time["time_seconds"]),
                str(stroke_time["meet_name"]),
                lead_off=index == 0,
            )
        )
    return _relay_lineup_from_legs(legs)


def build_relay_payload(
    connection: sqlite3.Connection,
    *,
    gender: str,
    age_group: str,
    relay_type: str,
    course: str = "Y",
) -> RelayResult:
    if relay_type not in RELAY_DEFINITIONS:
        raise ValueError("Choose a valid relay event.")
    requested_course = str(course or "").strip().upper()
    course_code = next(
        (
            code
            for code, label in SPREADSHEET_COURSE_LABELS.items()
            if requested_course in {code, label}
        ),
        None,
    )
    if course_code is None:
        raise ValueError("Choose a valid course.")
    current = current_course_season(date.today())
    season_id = current.season_id
    cycle_year = 1996 + season_id + 1
    age_contexts = contexts_for_age_groups(
        (age_group,),
        course=course_code,
        cycle_year=cycle_year,
    )
    relay_key: RelayType = relay_type
    relay_definition = RELAY_DEFINITIONS[relay_key]

    rows = fetch_relay_rows(
        connection,
        gender=gender,
        age_group=age_group,
        distance=int(relay_definition["distance"]),
        course_aliases=SPREADSHEET_COURSE_ALIASES[course_code],
        age_contexts=age_contexts,
    )
    for row in rows:
        row.update(
            assignment_metadata(row.pop("_season_assignment", None), (age_group,))
        )
        row.pop("_birth_date", None)
    swimmers = _build_swimmer_entries(rows)

    if relay_definition["kind"] == "free":
        optimal, alternates, warning = _free_lineups(swimmers)
    else:
        optimal, alternates, warning = _medley_lineups(swimmers)

    return {
        "relay_type": str(relay_definition["label"]),
        "filters": {
            "roster_season_id": season_id,
            "roster_label": current.label,
            "times_scope": "All seasons",
            "gender": gender,
            "age_group": age_group,
            "relay_type": relay_key,
            "course": SPREADSHEET_COURSE_LABELS[course_code],
            "course_code": course_code,
        },
        "warning": warning,
        "optimal": optimal,
        "alternates": alternates,
        "available_swimmers": _available_swimmers(swimmers),
    }
