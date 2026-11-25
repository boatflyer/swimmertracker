from dataclasses import dataclass
from datetime import date
from typing import Literal, Mapping

from swimresults.shared.ages import RecordedSwimAge, SeasonAgeAssignment, SeasonGroupMembership
from swimresults.shared.season import CourseSeason, meet_course_season
from swimresults.shared.standard_applicability import StandardApplicability
from swimresults.shared.time_utils import age_matches_group


@dataclass(frozen=True, slots=True)
class StandardsEdition:
    source: str
    family: str
    source_season: str
    source_url: str
    applies_from_season: int | None
    applies_through_season: int | None

    def __post_init__(self):
        StandardApplicability(self.applies_from_season, self.applies_through_season)

    @property
    def applicability(self):
        return StandardApplicability(self.applies_from_season, self.applies_through_season)

    def applies_on(self, swim_date: date) -> bool:
        return self.applicability.contains_date(swim_date)

    def metadata(self) -> dict:
        return {
            "source": self.source, "source_season": self.source_season,
            "source_url": self.source_url, **self.applicability.as_dict(),
        }


@dataclass(frozen=True, slots=True)
class HistoricalAgeGroup:
    membership: SeasonGroupMembership
    source: Literal["saved", "derived"]

    @classmethod
    def resolve(
        cls, season: CourseSeason, assignment: SeasonAgeAssignment | None,
        birth_date: str | None = None,
    ) -> "HistoricalAgeGroup | None":
        if assignment and (assignment.season_id, assignment.course_type) == (
            season.season_id, season.course_type,
        ):
            membership = cls._standards_membership(assignment)
            if membership is not None:
                return cls(membership, "saved")
        if birth_date:
            membership = cls._standards_membership(
                SeasonAgeAssignment.resolve(season, birth_date, None)
            )
            if membership is not None:
                return cls(membership, "derived")
        return None

    @staticmethod
    def _standards_membership(assignment: SeasonAgeAssignment) -> SeasonGroupMembership | None:
        return max(
            (
                member for member in assignment.memberships
                if type(member.age) is int and 0 <= member.age <= 120
                and isinstance(member.age_group, str)
                and age_matches_group(member.age, member.age_group)
            ),
            key=lambda member: member.age,
            default=None,
        )


@dataclass(frozen=True, slots=True)
class HistoricalSwimContext:
    swim_date: date | None
    recorded_age: RecordedSwimAge | None
    age_group: HistoricalAgeGroup | None = None

    @property
    def course_season(self) -> CourseSeason | None:
        return meet_course_season(self.swim_date) if self.swim_date else None

    @property
    def standards_age(self) -> int | None:
        return self.age_group.membership.age if self.age_group else None

    def metadata(self) -> dict:
        season = self.course_season
        member = self.age_group.membership if self.age_group else None
        return {
            "kind": "historical",
            "swim_date": self.swim_date.isoformat() if self.swim_date else None,
            "recorded_age": self.recorded_age,
            "roster_key": season.key if season else None,
            "age_group": member.age_group if member else None,
            "group_age": self.standards_age,
            "group_basis_date": member.basis_date if member else None,
            "group_basis_kind": member.basis_kind if member else None,
            "assignment_source": self.age_group.source if self.age_group else None,
        }

    @classmethod
    def from_result(cls, result: Mapping) -> "HistoricalSwimContext":
        try:
            swim_date = date.fromisoformat(str(result.get("meet_date") or ""))
        except ValueError:
            swim_date = None
        try:
            value = result.get("swimmer_age")
            age = int(value) if value not in (None, "") and not isinstance(value, bool) else None
            if age is not None and (str(age) != str(value) or not 0 <= age <= 120):
                age = None
        except (TypeError, ValueError):
            age = None
        return cls(swim_date, RecordedSwimAge(age) if age is not None else None)
