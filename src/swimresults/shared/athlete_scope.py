from typing import Any

from swimresults.shared.ages import SeasonAgeAssignment, age_day
from swimresults.shared.season import current_course_season
from swimresults.shared.season_age_scope import assignment_allows


def roster_scope_allows(
    form: Any, scope: dict | None, *, fallback_age: int | None = None
) -> bool:
    if not scope:
        return True
    allowed_gender = str(scope.get("allowed_gender") or "")
    group = str(scope.get("allowed_age_group") or "")
    if allowed_gender and str(form.get("gender") or "").upper() != allowed_gender:
        return False
    if not group:
        return True
    if "current_groups" in form:
        return group in (form.get("current_groups") or [])
    if "_season_assignment" in form:
        return assignment_allows(form.get("_season_assignment"), (group,))
    if form.get("swimmer_id") is not None:
        return False
    assignment = SeasonAgeAssignment.resolve(
        current_course_season(age_day()),
        str(form.get("birth_date") or "") or None,
        fallback_age,
    )
    return assignment_allows(assignment.to_json(), (group,))
