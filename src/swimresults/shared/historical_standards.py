from dataclasses import dataclass
from datetime import date
from typing import Mapping

from swimresults.shared.ages import RecordedSwimAge
from swimresults.shared.standard_applicability import StandardApplicability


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
class HistoricalSwimContext:
    swim_date: date | None
    recorded_age: RecordedSwimAge | None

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
