from __future__ import annotations

import re
from typing import Any


AGE_GROUPS = ["9 & under", "10", "11", "12", "13", "14", "15-16", "17-18"]
NATIONAL_AGE_GROUPS = ["10 & under", "11-12", "13-14", "15-16", "17-18"]
STANDARD_LABEL_ORDER = ["B", "BB", "A", "AA", "AAA", "AAAA"]
STANDARD_TIER_FILLS = {
    "B": "F4CCCC",
    "BB": "FFF2CC",
    "A": "D9EAD3",
    "AA": "CFE2F3",
    "AAA": "D9D2E9",
    "AAAA": "CCCCCC",
}
SPREADSHEET_COURSE_CODE = "Y"
SPREADSHEET_COURSE = "SCY"
SPREADSHEET_COURSE_LABELS = {
    "Y": "SCY",
    "S": "SCM",
    "L": "LCM",
}
SPREADSHEET_COURSE_ALIASES = {
    "Y": ("Y",),
    "S": ("M", "S"),
    "L": ("L",),
}
SPREADSHEET_COURSE_OPTIONS = (
    {"value": "Y", "label": "Short course yards (Y)"},
    {"value": "S", "label": "Short course meters (S)"},
    {"value": "L", "label": "Long course meters (L)"},
)

MEET_STANDARD_RULES: tuple[dict[str, Any], ...] = (
    {
        "profile": "illinois_age_group_champs",
        "label": "Age Groups",
        "meet_level": "age_group_champs",
        "patterns": (
            re.compile(r"\bspeedo\b.*\bage\s*group\b", re.IGNORECASE),
            re.compile(r"\bage\s*group\b.*\b(speedo|champ\w*|state)\b", re.IGNORECASE),
        ),
    },
    {
        "profile": "illinois_regional",
        "label": "Regionals",
        "meet_level": "regional",
        "patterns": (
            re.compile(r"\bspeedo\b.*\bregional", re.IGNORECASE),
            re.compile(r"\bregionals?\b", re.IGNORECASE),
        ),
    },
)

FMC_2526_11_12_MEET_FILTERS: tuple[dict[str, Any], ...] = (
    {"tokens": ("hpac sprint fest",), "dates": {"09-27", "09-28"}},
    {
        "tokens": (
            "josh church race me",
            "speedo roundup swim meet",
            "duel meet",
        ),
        "dates": {"10-25", "10-26"},
    },
    {"tokens": ("mac november invitational",), "dates": {"11-07", "11-08", "11-09"}},
    {"tokens": ("speedo classic",), "dates": {"11-21", "11-22", "11-23"}},
    {"tokens": ("cwac rise mid season challenge",), "dates": {"12-06", "12-07"}},
    {
        "tokens": (
            "fg pst 35th annual winter championship",
            "fox holiday classic",
            "florida",
        ),
        "dates": {"12-11", "12-12", "12-13", "12-14"},
    },
    {"tokens": ("mid d tt",), "dates": {"12-30"}},
    {"tokens": ("hosc polar plunge", "hornets"), "dates": {"01-09", "01-10", "01-11"}},
    {
        "tokens": ("circle city classic", "lwsa", "circle city"),
        "dates": {"01-23", "01-24", "01-25"},
    },
    {"tokens": ("px3 go for the cut", "px3"), "dates": {"02-07", "02-08"}},
    {"tokens": ("feed the fire",), "dates": {"02-21", "02-22"}},
    {
        "tokens": ("winter isi regionals", "regionals hosted by bsc", "regionals"),
        "dates": {"02-27", "02-28", "03-01"},
    },
    {
        "tokens": ("illinois lsc 11 14 championship", "state"),
        "dates": {"03-12", "03-13", "03-14", "03-15"},
    },
)
FMC_2526_MANUAL_MEET_FILTERS: dict[str, tuple[dict[str, Any], ...]] = {
    "11-12": FMC_2526_11_12_MEET_FILTERS,
}
FMC_TEAM_MEET_MIN_SWIMMERS = 2
FMC_TEAM_MEET_KEYWORDS: tuple[str, ...] = (
    "regional",
    "regionals",
    "championship",
    "state",
    "speedo classic",
    "feed the fire",
    "go for the cut",
    "circle city",
    "polar plunge",
    "hpac",
    "mid season challenge",
    "winter championship",
    "holiday classic",
)

SHARE_LINK_DEFAULT_HOURS = 168
SHARE_LINK_DEFAULT_LABEL = "Parent Full Access"
PARENT_SHARE_SCOPE_RESULTS_PAGE = "results_page"
PARENT_SHARE_SCOPE_SPREADSHEET = "spreadsheet_all"
PARENT_SHARE_SCOPE_SPREADSHEET_GROUP = "spreadsheet_group"
PARENT_SHARE_SCOPES = {
    PARENT_SHARE_SCOPE_RESULTS_PAGE,
    PARENT_SHARE_SCOPE_SPREADSHEET,
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
}
