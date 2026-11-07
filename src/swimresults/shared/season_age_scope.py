from datetime import date
from swimresults.shared.ages import SeasonAgeAssignment
from swimresults.shared.season import current_course_season
from swimresults.shared.time_utils import age_matches_group


def assignment_sql(
    swimmer_column: str, season_id: int | None, course_type: str | None
) -> str:
    current = current_course_season(date.today())
    season = current.season_id if season_id is None else int(season_id)
    course = current.course_type if course_type is None else course_type
    if course not in {"short", "long"}:
        raise ValueError("Choose a seasonal roster course.")
    if season_id is None and course_type is None:
        roster = f"""(SELECT team_roster_id FROM team_rosters
            WHERE roster_kind='seasonal' AND (season_id < {season} OR
                (season_id={season} AND CASE course_type WHEN 'short' THEN 0 ELSE 1 END <= {0 if course == "short" else 1}))
            ORDER BY season_id DESC, CASE course_type WHEN 'long' THEN 1 ELSE 0 END DESC LIMIT 1)"""
        target = f"ar.team_roster_id={roster}"
    else:
        target = f"ar.season_id={season} AND ar.course_type='{course}'"
    return f"""(SELECT a.assignment_json FROM season_age_assignments a
        JOIN team_rosters ar ON ar.team_roster_id=a.team_roster_id
        WHERE a.swimmer_id={swimmer_column} AND ar.roster_kind='seasonal'
        AND {target} LIMIT 1)"""


def assignment_filter_sql(
    swimmer_column: str,
    season_id: int | None,
    course_type: str | None,
    groups: tuple[str, ...],
) -> tuple[str, list[object]]:
    from swimresults.shared.time_utils import age_group_bounds

    checks, params = [], []
    for group in groups:
        minimum, maximum = age_group_bounds(group)
        if minimum is None and maximum is None:
            continue
        parts = []
        if minimum is not None:
            parts.append("json_extract(m.value,'$.age')>=?")
            params.append(minimum)
        if maximum is not None:
            parts.append("json_extract(m.value,'$.age')<=?")
            params.append(maximum)
        checks.append("(" + " AND ".join(parts) + ")")
    return (
        f"EXISTS(SELECT 1 FROM json_each({assignment_sql(swimmer_column, season_id, course_type)},'$.memberships') m WHERE {' OR '.join(checks) or '0'})",
        params,
    )


def assignment_allows(value: str | None, groups: tuple[str, ...]) -> bool:
    return bool(value) and any(
        age_matches_group(member.age, group)
        for member in SeasonAgeAssignment.from_json(value).memberships
        for group in groups
    )
