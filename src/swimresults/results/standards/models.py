from __future__ import annotations

from typing import TypedDict


class StandardClassification(TypedDict):
    standard_label: str | None
    standard_class: str
    age_group: str | None
    standard_profile: str | None
    standard_appearance: dict | None


class IllinoisQualification(TypedDict):
    illinois_age_label: str | None
    regional_cut: str | None
    regional_qualified: bool
    age_group_cut: str | None
    age_group_qualified: bool
