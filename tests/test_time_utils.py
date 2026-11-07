from datetime import date

from swimresults.shared.season import (
    course_season,
    course_type_for_date,
    current_course_season,
    is_course_season_available,
    meet_course_season,
    meet_course_type_for_date,
    season_course_sort_key,
)
from swimresults.shared.time_utils import age_group_for_age, age_matches_group, coach_age_band_for_age, event_age_bounds, event_age_matches_groups, format_swim_time_seconds, illinois_age_label, parse_swim_time_text, standards_age_group_for_coach_band, standards_event_components


def test_manual_personal_best_event_and_time_parsing_is_canonical() -> None:
    assert standards_event_components("50 FR") == (50, "1")
    assert standards_event_components("200 IM") == (200, "5")
    assert standards_event_components("200 Free Relay") is None

    assert parse_swim_time_text("29.51") == 29.51
    assert parse_swim_time_text("1:02.34") == 62.34
    assert parse_swim_time_text("1:01:02.34") == 3662.34
    assert parse_swim_time_text("0") is None
    assert parse_swim_time_text("1:60.00") is None
    assert parse_swim_time_text("not a time") is None
    assert format_swim_time_seconds(29.5) == "29.50"
    assert format_swim_time_seconds(62.34) == "1:02.34"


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


def test_course_season_is_the_canonical_roster_and_competition_period() -> None:
    short = course_season(30, "short")
    long = course_season(30, "L")

    assert short.key == "30:short"
    assert short.label == "2026-2027 Short Course"
    assert short.roster_available_on == date(2026, 8, 1)
    assert short.competition_starts_on == date(2026, 9, 1)
    assert short.competition_ends_on == date(2027, 3, 31)
    assert long.key == "30:long"
    assert long.label == "2026-2027 Long Course"
    assert long.roster_available_on == date(2027, 3, 1)
    assert long.competition_starts_on == date(2027, 4, 1)
    assert long.competition_ends_on == date(2027, 8, 31)

    assert is_course_season_available(30, "short", as_of=date(2026, 9, 25))
    assert not is_course_season_available(30, "long", as_of=date(2026, 9, 25))
    assert is_course_season_available(30, "long", as_of=date(2027, 3, 1))
    assert current_course_season(date(2026, 8, 1)) == short
    assert meet_course_season(date(2026, 8, 31)) == course_season(29, "long")
    assert current_course_season(date(2026, 9, 25)) == short
    assert current_course_season(date(2027, 3, 1)) == long
    assert meet_course_season(date(2027, 3, 31)) == short
    assert meet_course_season(date(2027, 4, 1)) == long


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
