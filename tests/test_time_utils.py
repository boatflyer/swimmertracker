from shared.time_utils import (
    age_group_for_age,
    age_matches_group,
    coach_age_band_for_age,
    illinois_age_label,
    standards_age_group_for_coach_band,
)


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
