from datetime import date
from typing import Any


from swimresults.shared.season import (
    course_label,
    is_course_season_available,
    roster_season_label,
    season_course_sort_key,
)

from swimresults.athletes.rosters.service import current_season_defaults


from swimresults.results.groups.repository import fetch_spreadsheet_season_courses


def season_options(
    connection: Any,
    *,
    allowed_season_id: int | None = None,
    reference_date: date | None = None,
) -> list[dict[str, Any]]:
    as_of = reference_date or date.today()
    defaults = current_season_defaults(as_of)
    pairs = {
        (int(row["season_id"]), str(row["course_code"]))
        for row in fetch_spreadsheet_season_courses(
            connection, allowed_season_id=allowed_season_id
        )
    }
    pairs.add(
        (
            int(defaults["season_id"]),
            "Y" if defaults["course_type"] == "short" else "L",
        )
    )
    season_ids = {season_id for season_id, _course_code in pairs}
    pairs.update(
        (season_id, course_code)
        for season_id in season_ids
        for course_code in ("Y", "L")
    )
    pairs = {
        pair
        for pair in pairs
        if is_course_season_available(*pair, as_of=as_of)
    }
    if allowed_season_id is not None:
        pairs = {pair for pair in pairs if pair[0] == allowed_season_id}
    labels = [
        roster_season_label(season_id, course_code) for season_id, course_code in pairs
    ]
    duplicate_labels = {label for label in labels if labels.count(label) > 1}
    return [
        {
            "id": f"{season_id}:{course_code}",
            "season_id": season_id,
            "course": course_code,
            "label": (
                f"{roster_season_label(season_id, course_code)} · {course_label(course_code)}"
                if roster_season_label(season_id, course_code) in duplicate_labels
                else roster_season_label(season_id, course_code)
            ),
        }
        for season_id, course_code in sorted(
            pairs,
            key=lambda item: season_course_sort_key(item[0], item[1]),
        )
    ]


def default_season_key(options: list[dict[str, Any]]) -> str:
    defaults = current_season_defaults()
    requested = (
        f"{defaults['season_id']}:{'Y' if defaults['course_type'] == 'short' else 'L'}"
    )
    if any(str(option["id"]) == requested for option in options):
        return requested
    return str(options[0]["id"]) if options else ""
