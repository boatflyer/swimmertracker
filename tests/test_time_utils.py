from datetime import date

from shared.season import course_type_for_date, meet_course_type_for_date, season_course_sort_key
from shared.time_utils import (
    age_group_for_age,
    age_matches_group,
    coach_age_band_for_age,
    event_age_bounds,
    event_age_matches_groups,
    illinois_age_label,
    standards_age_group_for_coach_band,
)


def test_event_age_ranges_support_hy3_and_meet_manager_eligibility() -> None:
    assert event_age_bounds("11-12") == (11, 12)
    assert event_age_bounds("0-109") == (0, 109)
    assert event_age_matches_groups("11-12", ("11",)) is True
    assert event_age_matches_groups("11-12", ("13",)) is False
    assert event_age_matches_groups("0-109", (">18",)) is True
    assert event_age_matches_groups(None, ("11",)) is None


def test_meet_course_seasons_follow_the_competition_calendar() -> None:
    assert meet_course_type_for_date(date(2026, 3, 31)) == "short"
    assert meet_course_type_for_date(date(2026, 4, 1)) == "long"
    assert meet_course_type_for_date(date(2026, 8, 31)) == "long"
    assert meet_course_type_for_date(date(2026, 9, 1)) == "short"


def test_season_course_order_is_newest_year_then_long_before_short() -> None:
    values = [(29, "long"), (30, "long"), (29, "short"), (30, "short")]
    assert sorted(values, key=lambda row: season_course_sort_key(*row)) == [
        (30, "long"),
        (30, "short"),
        (29, "long"),
        (29, "short"),
    ]


def test_roster_course_becomes_current_one_month_before_competition_starts() -> None:
    assert course_type_for_date(date(2026, 2, 28)) == "short"
    assert course_type_for_date(date(2026, 3, 1)) == "long"
    assert course_type_for_date(date(2026, 7, 31)) == "long"
    assert course_type_for_date(date(2026, 8, 1)) == "short"


def test_coach_age_band_boundaries() -> None:
    expected = {
        9: "9 & under",
        10: "10",
        11: "11",
        12: "12",
        13: "13",
        14: "14",
        15: "15-16",
        16: "15-16",
        17: "17-18",
        18: "17-18",
    }
    assert {age: coach_age_band_for_age(age) for age in expected} == expected
    assert coach_age_band_for_age(19) == ">18"


def test_coach_bands_map_to_source_defined_standard_groups() -> None:
    assert standards_age_group_for_coach_band("9 & under") == "10 & under"
    assert standards_age_group_for_coach_band("10") == "10 & under"
    assert standards_age_group_for_coach_band("11") == "11-12"
    assert standards_age_group_for_coach_band("12") == "11-12"
    assert standards_age_group_for_coach_band("13") == "13-14"
    assert standards_age_group_for_coach_band("14") == "13-14"
    assert age_group_for_age(18) == "17-18"
    assert age_group_for_age(19) == ">18"


def test_legacy_combined_scopes_and_senior_boundaries_remain_valid() -> None:
    assert age_matches_group(11, "11-12")
    assert age_matches_group(12, "11-12")
    assert not age_matches_group(13, "11-12")
    assert age_matches_group(17, "17-18")
    assert age_matches_group(18, "17-18")
    assert not age_matches_group(19, "17-18")
    assert age_matches_group(19, ">18")
    assert age_matches_group(26, ">18")
    assert not age_matches_group(18, ">18")
    assert illinois_age_label(14) == "14"
    assert illinois_age_label(15) == "15-18"
    assert illinois_age_label(18) == "15-18"
    assert illinois_age_label(19) is None
