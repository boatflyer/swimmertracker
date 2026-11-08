from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from swimresults.shared.season import SEASON_EPOCH_YEAR, meet_season_id_for_date, season_year_label

MIN_STANDARD_SEASON = 1900 - SEASON_EPOCH_YEAR
MAX_STANDARD_SEASON = 2199 - SEASON_EPOCH_YEAR

_selected_season = ContextVar("standards_season", default=None)


class StandardScope(StrEnum):
    GLOBAL = "global"
    CLUB = "club"

    @property
    def editable(self):
        return self is StandardScope.CLUB


@dataclass(frozen=True, slots=True)
class StandardApplicability:
    applies_from_season: int | None = None
    applies_through_season: int | None = None

    def __post_init__(self):
        for value in (self.applies_from_season, self.applies_through_season):
            if value is not None and (type(value) is not int or not MIN_STANDARD_SEASON <= value <= MAX_STANDARD_SEASON):
                raise ValueError("Choose a season between 1900–1901 and 2199–2200.")
        if (self.applies_from_season is not None and self.applies_through_season is not None
                and self.applies_from_season > self.applies_through_season):
            raise ValueError("The last season must be on or after the first season.")

    @classmethod
    def from_value(cls, value):
        return cls(value.get("applies_from_season"), value.get("applies_through_season"))

    def contains(self, season_id):
        return ((self.applies_from_season is None or season_id >= self.applies_from_season)
                and (self.applies_through_season is None or season_id <= self.applies_through_season))

    def contains_date(self, value):
        return self.contains(meet_season_id_for_date(value))

    def overlaps(self, other):
        return ((self.applies_from_season is None or other.applies_through_season is None
                 or self.applies_from_season <= other.applies_through_season)
                and (other.applies_from_season is None or self.applies_through_season is None
                     or other.applies_from_season <= self.applies_through_season))

    def as_dict(self):
        return {"applies_from_season": self.applies_from_season,
                "applies_through_season": self.applies_through_season}

    @property
    def label(self):
        first, last = self.applies_from_season, self.applies_through_season
        if first is None and last is None:
            return "All seasons"
        if first == last:
            return season_year_label(first)
        if last is None:
            return f"{season_year_label(first)} onward"
        if first is None:
            return f"Through {season_year_label(last)}"
        return f"{season_year_label(first)} to {season_year_label(last)}"


def comparison_season():
    selected = _selected_season.get()
    return selected if selected is not None else meet_season_id_for_date(date.today())


@contextmanager
def standards_for_season(season_id):
    token = _selected_season.set(season_id)
    try:
        yield
    finally:
        _selected_season.reset(token)
