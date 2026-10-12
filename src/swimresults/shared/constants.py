from __future__ import annotations

import re
from typing import Any


AGE_GROUPS = ["9 & under", "10", "11", "12", "13", "14", "15-16", "17-18", ">18"]
NATIONAL_AGE_GROUPS = ["10 & under", "11-12", "13-14", "15-16", "17-18"]
STANDARD_LABEL_ORDER = ["B", "BB", "A", "AA", "AAA", "AAAA"]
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

SHARE_LINK_DEFAULT_LABEL = "Parent Full Access"
PARENT_SHARE_SCOPE_RESULTS_PAGE = "results_page"
PARENT_SHARE_SCOPE_SPREADSHEET = "spreadsheet_all"
PARENT_SHARE_SCOPE_SPREADSHEET_GROUP = "spreadsheet_group"
PARENT_SHARE_SCOPES = {
    PARENT_SHARE_SCOPE_RESULTS_PAGE,
    PARENT_SHARE_SCOPE_SPREADSHEET,
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP,
}
