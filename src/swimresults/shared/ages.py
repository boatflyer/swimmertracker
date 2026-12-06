from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime, time, timedelta, timezone
from typing import NewType

from swimresults.shared.championship_calendar import (
    AgeContextResolver,
    contexts_for_age_groups,
)
from swimresults.shared.constants import AGE_GROUPS
from swimresults.shared.season import CourseSeason
from swimresults.shared.time_utils import age_matches_group, age_on_date

AGE_TIMEZONE = timezone(timedelta(hours=-5))
SEASON_AGE_RULE = "championship-first-day-v1"
RecordedSwimAge = NewType("RecordedSwimAge", int)
CompetitionAge = NewType("CompetitionAge", int)


def age_day(instant: datetime | None = None) -> date:
    instant = instant or datetime.now(UTC)
    if instant.tzinfo is None:
        raise ValueError("An age refresh requires an aware instant.")
    return instant.astimezone(AGE_TIMEZONE).date()


def next_age_boundary(instant: datetime | None = None) -> datetime:
    instant = instant or datetime.now(UTC)
    return datetime.combine(
        age_day(instant) + timedelta(days=1), time(), AGE_TIMEZONE
    ).astimezone(UTC)


def _fallback_age(value: object) -> int | None:
    try:
        age = int(value) if value is not None else None
    except (ValueError, TypeError):
        return None
    return age if age is not None and age >= 0 else None


@dataclass(frozen=True, slots=True)
class CurrentAge:
    age: int | None
    calculated_on: date | None
    next_refresh_on: date | None
    source: str

    @classmethod
    def calculate(
        cls, birth_date: str | None, imported_age: int | None, on_date: date
    ) -> CurrentAge:
        age = age_on_date(birth_date, on_date)
        if age is None:
            fallback = _fallback_age(imported_age)
            return cls(
                fallback,
                None,
                None,
                "imported_age" if fallback is not None else "unknown",
            )
        if age < 0:
            return cls(None, None, None, "unknown")
        born = date.fromisoformat(birth_date)
        year = on_date.year
        while True:
            try:
                birthday = date(year, born.month, born.day)
            except ValueError:
                birthday = date(year, 3, 1)
            if birthday > on_date:
                break
            year += 1
        return cls(age, on_date, birthday, "dob")


@dataclass(frozen=True, slots=True)
class SeasonGroupMembership:
    age_group: str
    age: int
    basis_kind: str
    basis_date: str | None
    basis_source: str | None


@dataclass(frozen=True, slots=True)
class SeasonAgeAssignment:
    season_id: int
    course_type: str
    cycle_year: int
    cycle: str
    rule_version: str
    evidence_kind: str
    memberships: tuple[SeasonGroupMembership, ...]

    @property
    def groups(self) -> tuple[str, ...]:
        return tuple(member.age_group for member in self.memberships)

    @classmethod
    def resolve(
        cls, season: CourseSeason, birth_date: str | None, legacy_age: int | None
    ) -> SeasonAgeAssignment:
        contexts = contexts_for_age_groups(
            AGE_GROUPS,
            course="L" if season.course_type == "long" else "Y",
            cycle_year=season.end_year,
        )
        fallback = _fallback_age(legacy_age)
        resolved = AgeContextResolver().resolve(birth_date, fallback, contexts)
        memberships = tuple(
            SeasonGroupMembership(context.age_group, age, kind, cutoff, source)
            for context, age, kind, cutoff, source in resolved.evaluations
            if age_matches_group(age, context.age_group)
            and age is not None
            and age >= 0
        )
        evidence_age = age_on_date(birth_date, season.competition_ends_on)
        valid_dob = evidence_age is not None and evidence_age >= 0
        return cls(
            season.season_id,
            season.course_type,
            season.end_year,
            "summer" if season.course_type == "long" else "winter",
            SEASON_AGE_RULE,
            "dob" if valid_dob else "legacy_age" if fallback is not None else "unknown",
            memberships,
        )

    def to_json(self) -> str:
        return json.dumps(asdict(self), sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_json(cls, value: str) -> SeasonAgeAssignment:
        data = json.loads(value)
        data["memberships"] = tuple(
            SeasonGroupMembership(**member) for member in data["memberships"]
        )
        return cls(**data)

    def memberships_for(self, groups: tuple[str, ...]) -> tuple[SeasonGroupMembership, ...]:
        return tuple(
            m
            for m in self.memberships
            if not groups
            or any(
                group == m.age_group or age_matches_group(m.age, group)
                for group in groups
            )
        )

    def metadata(self, groups: tuple[str, ...] = ()) -> dict[str, object]:
        members = self.memberships_for(groups)
        selected = members[0] if len(members) == 1 else None
        return {
            "current_groups": [m.age_group for m in members],
            "group_age": selected.age if selected else None,
            "group_basis_kind": selected.basis_kind if selected else None,
            "group_basis_date": selected.basis_date if selected else None,
            "group_basis_source": selected.basis_source if selected else None,
        }


def assignment_metadata(
    value: str | None, groups: tuple[str, ...] = ()
) -> dict[str, object]:
    if value:
        return SeasonAgeAssignment.from_json(value).metadata(groups)
    return {
        "current_groups": [],
        "group_age": None,
        "group_basis_kind": None,
        "group_basis_date": None,
        "group_basis_source": None,
    }
