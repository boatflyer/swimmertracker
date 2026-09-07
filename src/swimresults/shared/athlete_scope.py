from typing import Any
from swimresults.shared.championship_calendar import (
    contexts_for_age_groups,
    group_metadata,
)
from swimresults.shared.time_utils import age_on_date


def roster_scope_allows(
    form: Any, scope: dict | None, *, fallback_age: int | None = None
) -> bool:
    if not scope:
        return True
    allowed_gender = str(scope.get("allowed_gender") or "")
    allowed_age_group = str(scope.get("allowed_age_group") or "")
    gender = str(form.get("gender") or "").upper()
    age = age_on_date(str(form.get("birth_date") or ""))
    if age is None:
        age = fallback_age
    if allowed_age_group:
        metadata = group_metadata(
            str(form.get("birth_date") or "") or None,
            age,
            contexts_for_age_groups((allowed_age_group,)),
        )
        return (
            not allowed_gender or gender == allowed_gender
        ) and allowed_age_group in metadata["current_groups"]
    return not allowed_gender or gender == allowed_gender
