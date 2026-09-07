from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable

from swimresults.shared.time_utils import (
    age_group_bounds,
    age_matches_group,
    age_on_date,
)


CHAMPIONSHIP_SOURCE_URL = (
    "https://www.gomotionapp.com/team/ilslsc/page/events/championship-meets"
)


@dataclass(frozen=True)
class ChampionshipDate:
    cycle_year: int
    cycle: str
    level: str
    first_day: date
    last_day: date
    kind: str
    source: str | None

    @property
    def basis_date(self) -> str:
        return self.first_day.isoformat()


@dataclass(frozen=True)
class AgeGroupContext:
    age_group: str
    championship: ChampionshipDate | None
    basis_kind: str
    basis_source: str | None

    @property
    def basis_date(self) -> str | None:
        return self.championship.basis_date if self.championship else None

    @property
    def cycle_year(self) -> int | None:
        return self.championship.cycle_year if self.championship else None

    @property
    def cycle(self) -> str | None:
        return self.championship.cycle if self.championship else None


_PUBLISHED_DATES: dict[tuple[int, str, str], tuple[date, date]] = {
    (2024, "winter", "senior"): (date(2024, 2, 29), date(2024, 3, 3)),
    (2024, "winter", "age_group"): (date(2024, 3, 7), date(2024, 3, 10)),
    (2024, "summer", "age_group"): (date(2024, 7, 18), date(2024, 7, 21)),
    (2024, "summer", "senior"): (date(2024, 7, 25), date(2024, 7, 28)),
    (2025, "winter", "senior"): (date(2025, 3, 6), date(2025, 3, 9)),
    (2025, "winter", "10u"): (date(2025, 3, 8), date(2025, 3, 9)),
    (2025, "winter", "age_group"): (date(2025, 3, 13), date(2025, 3, 16)),
    (2025, "summer", "age_group"): (date(2025, 7, 24), date(2025, 7, 27)),
    (2025, "summer", "senior"): (date(2025, 7, 31), date(2025, 8, 3)),
    (2025, "summer", "10u"): (date(2025, 8, 2), date(2025, 8, 3)),
    (2026, "winter", "senior"): (date(2026, 3, 5), date(2026, 3, 8)),
    (2026, "winter", "10u"): (date(2026, 3, 7), date(2026, 3, 8)),
    (2026, "winter", "age_group"): (date(2026, 3, 12), date(2026, 3, 15)),
    (2026, "summer", "senior"): (date(2026, 7, 23), date(2026, 7, 26)),
    (2026, "summer", "10u"): (date(2026, 7, 25), date(2026, 7, 26)),
    (2026, "summer", "age_group"): (date(2026, 7, 30), date(2026, 8, 2)),
}

_PUBLISHED_THROUGH_YEAR = max(year for year, _cycle, _level in _PUBLISHED_DATES)
_PREDICTED_OFFSETS = {"senior": 6, "10u": 8, "age_group": 13}
_PREDICTED_DURATIONS = {"senior": 3, "10u": 1, "age_group": 3}


def normalize_course(course: str | None) -> str | None:
    normalized = str(course or "").strip().upper()
    if normalized in {"Y", "SCY"}:
        return "SCY"
    if normalized in {"M", "S", "SCM"}:
        return "SCM"
    if normalized in {"L", "LCM"}:
        return "LCM"
    return None


def championship_cycle_for_course(course: str | None) -> str | None:
    normalized = normalize_course(course)
    if normalized in {"SCY", "SCM"}:
        return "winter"
    if normalized == "LCM":
        return "summer"
    return None


def championship_level_for_age_group(age_group: str) -> str | None:
    minimum, maximum = age_group_bounds(age_group)
    if minimum is None and maximum is None:
        return None
    if minimum is not None and minimum > 18:
        return None
    if maximum is not None and maximum <= 10:
        return "10u"
    if maximum is not None and maximum <= 14:
        return "age_group"
    if minimum is not None and minimum >= 15:
        return "senior"
    return None


def _last_friday(year: int, month: int) -> date:
    candidate = date(year, month + 1, 1) - timedelta(days=1)
    return candidate - timedelta(days=(candidate.weekday() - 4) % 7)


def _second_friday_after_july_fourth(year: int) -> date:
    july_fourth = date(year, 7, 4)
    days_until_friday = (4 - july_fourth.weekday()) % 7
    first_friday = july_fourth + timedelta(days=days_until_friday or 7)
    return first_friday + timedelta(days=7)


def _predicted_date(year: int, cycle: str, level: str) -> tuple[date, date]:
    if cycle == "winter":
        anchor = _last_friday(year, 2)
    elif cycle == "summer":
        anchor = _second_friday_after_july_fourth(year)
    else:
        raise ValueError(f"Unsupported championship cycle: {cycle}")
    first_day = anchor + timedelta(days=_PREDICTED_OFFSETS[level])
    last_day = first_day + timedelta(days=_PREDICTED_DURATIONS[level])
    return first_day, last_day


def resolve_championship_date(
    year: int, cycle: str, level: str
) -> ChampionshipDate | None:
    normalized_cycle = str(cycle).strip().lower()
    normalized_level = str(level).strip().lower()
    key = (int(year), normalized_cycle, normalized_level)
    published = _PUBLISHED_DATES.get(key)
    if published is None:
        if int(year) <= _PUBLISHED_THROUGH_YEAR:
            return None
        first_day, last_day = _predicted_date(
            int(year), normalized_cycle, normalized_level
        )
        return ChampionshipDate(
            cycle_year=int(year),
            cycle=normalized_cycle,
            level=normalized_level,
            first_day=first_day,
            last_day=last_day,
            kind="predicted",
            source=CHAMPIONSHIP_SOURCE_URL,
        )
    return ChampionshipDate(
        cycle_year=int(year),
        cycle=normalized_cycle,
        level=normalized_level,
        first_day=published[0],
        last_day=published[1],
        kind="published",
        source=CHAMPIONSHIP_SOURCE_URL,
    )


def championship_date_for_age_group(
    year: int, cycle: str, age_group: str
) -> ChampionshipDate | None:
    level = championship_level_for_age_group(age_group)
    if level is None:
        raise ValueError(f"Unsupported age group: {age_group}")
    if int(year) <= 2024 and level == "10u":
        level = "age_group"
    return resolve_championship_date(int(year), cycle, level)


def _candidate_dates(
    age_group: str, reference_date: date
) -> Iterable[ChampionshipDate]:
    first_year = max(_PUBLISHED_THROUGH_YEAR - 2, reference_date.year - 1)
    for year in range(first_year, reference_date.year + 3):
        for cycle in ("winter", "summer"):
            championship = championship_date_for_age_group(year, cycle, age_group)
            if championship is not None:
                yield championship


def current_or_next_championship(
    age_group: str,
    *,
    reference_date: date | None = None,
) -> ChampionshipDate:
    today = reference_date or date.today()
    candidates = sorted(
        _candidate_dates(age_group, today), key=lambda item: item.first_day
    )
    active = [item for item in candidates if item.first_day <= today <= item.last_day]
    if active:
        return active[0]
    upcoming = [item for item in candidates if item.first_day > today]
    if upcoming:
        return upcoming[0]
    championship = championship_date_for_age_group(
        max(today.year + 1, _PUBLISHED_THROUGH_YEAR + 1), "winter", age_group
    )
    if championship is None:
        raise ValueError(f"No championship date available for {age_group}")
    return championship


def resolve_age_group_context(
    age_group: str,
    *,
    course: str | None = None,
    cycle_year: int | None = None,
    reference_date: date | None = None,
) -> AgeGroupContext:
    if cycle_year is not None:
        cycle = championship_cycle_for_course(course)
        if cycle is None:
            championship = current_or_next_championship(
                age_group, reference_date=reference_date
            )
        else:
            championship = championship_date_for_age_group(
                int(cycle_year), cycle, age_group
            )
        if championship is None:
            return AgeGroupContext(
                age_group=age_group,
                championship=None,
                basis_kind="imported_age",
                basis_source=None,
            )
        return AgeGroupContext(
            age_group=age_group,
            championship=championship,
            basis_kind=championship.kind,
            basis_source=championship.source,
        )
    if course:
        cycle = championship_cycle_for_course(course)
        if cycle is not None:
            today = reference_date or date.today()
            selected = current_or_next_championship(age_group, reference_date=today)
            matching = [
                item
                for item in _candidate_dates(age_group, today)
                if item.cycle == cycle
                and (item.first_day <= today <= item.last_day or item.first_day > today)
            ]
            championship = (
                sorted(matching, key=lambda item: item.first_day)[0]
                if matching
                else selected
            )
            return AgeGroupContext(
                age_group=age_group,
                championship=championship,
                basis_kind=championship.kind,
                basis_source=championship.source,
            )
    championship = current_or_next_championship(
        age_group, reference_date=reference_date
    )
    return AgeGroupContext(
        age_group=age_group,
        championship=championship,
        basis_kind=championship.kind,
        basis_source=championship.source,
    )


def contexts_for_age_groups(
    age_groups: Iterable[str],
    *,
    course: str | None = None,
    cycle_year: int | None = None,
    reference_date: date | None = None,
) -> tuple[AgeGroupContext, ...]:
    contexts: list[AgeGroupContext] = []
    seen: set[str] = set()
    for age_group in age_groups:
        normalized = str(age_group or "").strip()
        minimum, maximum = age_group_bounds(normalized)
        if (
            not normalized
            or normalized in seen
            or (minimum is None and maximum is None)
        ):
            continue
        seen.add(normalized)
        if championship_level_for_age_group(normalized) is None:
            contexts.append(
                AgeGroupContext(
                    age_group=normalized,
                    championship=None,
                    basis_kind="imported_age",
                    basis_source=None,
                )
            )
            continue
        contexts.append(
            resolve_age_group_context(
                normalized,
                course=course,
                cycle_year=cycle_year,
                reference_date=reference_date,
            )
        )
    return tuple(contexts)


def _shift_years(value: date, years: int) -> date:
    try:
        return value.replace(year=value.year + years)
    except ValueError:
        return value.replace(year=value.year + years, day=28)


def dob_range_for_age_group(
    age_group: str, basis_date: date
) -> tuple[date | None, date | None]:
    minimum, maximum = age_group_bounds(age_group)
    if minimum is None and maximum is None:
        return None, None
    lower_exclusive = (
        _shift_years(basis_date, -(maximum + 1)) if maximum is not None else None
    )
    upper_inclusive = (
        _shift_years(basis_date, -minimum) if minimum is not None else basis_date
    )
    return lower_exclusive, upper_inclusive


def age_filter_sql(
    contexts: Iterable[AgeGroupContext],
    *,
    birth_date_column: str = "p.birth_date",
    imported_age_column: str = "s.swimmer_age",
) -> tuple[str, list[object]]:
    clauses: list[str] = []
    params: list[object] = []
    for context in contexts:
        minimum, maximum = age_group_bounds(context.age_group)
        fallback_parts: list[str] = []
        fallback_params: list[object] = []
        if minimum is not None:
            fallback_parts.append(f"{imported_age_column} >= ?")
            fallback_params.append(minimum)
        if maximum is not None:
            fallback_parts.append(f"{imported_age_column} <= ?")
            fallback_params.append(maximum)
        if not fallback_parts:
            continue
        championship = context.championship
        if championship is None:
            clauses.append(f"({' AND '.join(fallback_parts)})")
            params.extend(fallback_params)
            continue
        lower_exclusive, upper_inclusive = dob_range_for_age_group(
            context.age_group,
            championship.first_day,
        )
        if lower_exclusive is None and upper_inclusive is None:
            continue
        dob_parts = [f"{birth_date_column} <= ?"]
        dob_params: list[object] = [upper_inclusive.isoformat()]
        if lower_exclusive is not None:
            dob_parts.insert(0, f"{birth_date_column} > ?")
            dob_params.insert(0, lower_exclusive.isoformat())
        clauses.append(
            "((COALESCE(%s, '') != '' AND %s) OR (COALESCE(%s, '') = '' AND (%s)))"
            % (
                birth_date_column,
                " AND ".join(dob_parts),
                birth_date_column,
                " AND ".join(fallback_parts) if fallback_parts else "0",
            )
        )
        params.extend(dob_params)
        params.extend(fallback_params)
    if not clauses:
        return "1 = 0", []
    return f"({' OR '.join(clauses)})", params


def age_for_context(
    birth_date: str | None,
    imported_age: int | None,
    context: AgeGroupContext,
) -> tuple[int | None, str, str | None, str | None]:
    championship = context.championship
    if birth_date and championship is not None:
        calculated = age_on_date(str(birth_date), championship.first_day)
        if calculated is not None:
            return (
                calculated,
                context.basis_kind,
                championship.basis_date,
                context.basis_source,
            )
    try:
        fallback = int(imported_age) if imported_age is not None else None
    except (TypeError, ValueError):
        fallback = None
    return fallback, "imported_age", None, None


def standards_age_for_contexts(
    birth_date: str | None,
    imported_age: int | None,
    contexts: Iterable[AgeGroupContext],
) -> int | None:
    contexts = tuple(contexts)
    matching_ages: list[int] = []
    for context in contexts:
        age = age_for_context(birth_date, imported_age, context)[0]
        if age is not None and age_matches_group(age, context.age_group):
            matching_ages.append(age)
    if matching_ages:
        return max(matching_ages)
    if len(contexts) == 1:
        return age_for_context(birth_date, imported_age, contexts[0])[0]
    try:
        return int(imported_age) if imported_age is not None else None
    except (TypeError, ValueError):
        return None


def group_metadata(
    birth_date: str | None,
    imported_age: int | None,
    contexts: Iterable[AgeGroupContext],
) -> dict[str, object]:
    contexts = tuple(contexts)
    memberships: list[
        tuple[AgeGroupContext, int | None, str, str | None, str | None]
    ] = []
    for context in contexts:
        age, basis_kind, basis_date, basis_source = age_for_context(
            birth_date, imported_age, context
        )
        if age_matches_group(age, context.age_group):
            memberships.append((context, age, basis_kind, basis_date, basis_source))

    current_groups: list[str] = []
    unique_memberships: list[
        tuple[AgeGroupContext, int | None, str, str | None, str | None]
    ] = []
    seen_groups: set[str] = set()
    for membership in memberships:
        group = membership[0].age_group
        if group in seen_groups:
            continue
        seen_groups.add(group)
        current_groups.append(group)
        unique_memberships.append(membership)
    memberships = unique_memberships
    selected = memberships[0] if len(memberships) == 1 else None
    if selected is None and len(contexts) == 1:
        context = next(iter(contexts), None)
        if context is not None:
            age, basis_kind, basis_date, basis_source = age_for_context(
                birth_date, imported_age, context
            )
            selected = (context, age, basis_kind, basis_date, basis_source)
    return {
        "current_groups": current_groups,
        "group_age": selected[1] if selected is not None else None,
        "group_basis_date": selected[3] if selected is not None else None,
        "group_basis_kind": selected[2] if selected is not None else None,
        "group_basis_source": selected[4] if selected is not None else None,
    }
