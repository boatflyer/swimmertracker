from dataclasses import dataclass
import re

from swimresults.shared.constants import (
    AGE_GROUPS,
    NATIONAL_AGE_GROUPS,
    STANDARD_LABEL_ORDER,
)
from swimresults.shared.time_utils import age_group_bounds


STANDARD_COURSES = ("SCY", "SCM", "LCM")
STANDARD_AGE_GROUPS = tuple(dict.fromkeys((*AGE_GROUPS, *NATIONAL_AGE_GROUPS, "15-18")))


def standard_age_sort_key(group):
    low, high = age_group_bounds(group)
    return (low or 0, high if high is not None else float("inf"))


ACHIEVEMENT_COLORS = {
    "B": "#f4cccc",
    "BB": "#fff2cc",
    "A": "#d9ead3",
    "AA": "#cfe2f3",
    "AAA": "#d9d2e9",
    "AAAA": "#cccccc",
}


@dataclass(frozen=True)
class AchievementAppearance:
    color: str | None = None
    bold: bool = False
    italic: bool = False
    underline: bool = False

    def __post_init__(self):
        if self.color is not None and (
            not isinstance(self.color, str)
            or not re.fullmatch(r"#[0-9a-fA-F]{6}", self.color)
        ):
            raise ValueError("Choose a six-digit achievement color.")
        if any(
            type(value) is not bool
            for value in (self.bold, self.italic, self.underline)
        ):
            raise ValueError("Bold, italic, and underline must be on or off.")

    @classmethod
    def for_label(cls, label):
        return cls(
            color=ACHIEVEMENT_COLORS.get(label),
            bold=label in {"Age Groups", "State", "Championships"},
            italic=label in {"Regional", "Regionals"},
        )

    @classmethod
    def from_value(cls, value, label=""):
        if value is None:
            return cls.for_label(label)
        if not isinstance(value, dict) or set(value) - {
            "color",
            "bold",
            "italic",
            "underline",
        }:
            raise ValueError(
                "Use color, bold, italic, and underline for achievement styling."
            )
        return cls(**{**cls.for_label(label).as_dict(), **value})

    def as_dict(self):
        return {
            "color": self.color.lower() if self.color else None,
            "bold": self.bold,
            "italic": self.italic,
            "underline": self.underline,
        }

    def with_inherited_color(self, donor):
        return AchievementAppearance(
            color=donor.color if donor else None,
            bold=self.bold,
            italic=self.italic,
            underline=self.underline,
        )

    def over(self, underlying):
        return AchievementAppearance(
            color=self.color or underlying.color,
            bold=self.bold or underlying.bold,
            italic=self.italic or underlying.italic,
            underline=self.underline or underlying.underline,
        )

    @property
    def foreground(self):
        if self.color is None:
            return "16140F"
        rgb = [int(self.color[offset : offset + 2], 16) for offset in (1, 3, 5)]
        return (
            "16140F"
            if sum(value * weight for value, weight in zip(rgb, (299, 587, 114)))
            >= 145000
            else "FFFDFA"
        )


@dataclass(frozen=True)
class StandardTableScope:
    age_group: str
    gender: str
    course: str

    def __post_init__(self):
        if (
            self.age_group not in STANDARD_AGE_GROUPS
            or self.gender not in {"M", "F"}
            or self.course not in STANDARD_COURSES
        ):
            raise ValueError("Choose a supported age group, gender, and course.")

    @property
    def key(self):
        return "|".join((self.gender, self.age_group, self.course))


def standard_groups_overlap(left, right):
    left_min, left_max = age_group_bounds(left)
    right_min, right_max = age_group_bounds(right)
    if (left_min, left_max) == (None, None) or (right_min, right_max) == (None, None):
        return False
    return max(left_min or 0, right_min or 0) <= min(
        left_max if left_max is not None else float("inf"),
        right_max if right_max is not None else float("inf"),
    )


def standard_css_class(label):
    return (
        f"standard-{label.lower()}"
        if label in STANDARD_LABEL_ORDER
        else "standard-custom"
        if label
        else "standard-none"
    )
