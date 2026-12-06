import pytest
from datetime import UTC, date, datetime
from dataclasses import FrozenInstanceError, replace
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3

from openpyxl import load_workbook

from swimresults.athletes.rosters.repository import create_or_update_season_roster, upsert_roster_member
from swimresults.athletes.profiles.ages.service import refresh_club_ages
from swimresults.imports.repository import upsert_identity_profile
from swimresults.platform.database import connect_results_db
from swimresults.results.standards.history import classify_historical_swim
from swimresults.results.standards.repository import copy_reference
from swimresults.results.standards.service import list_standard_sets, save_standard_set
from swimresults.results.groups.service import build_spreadsheet_payload
from swimresults.results.exports.service import build_export_sheets, render_current_view_csv, render_xlsx_export
from swimresults.shared.ages import SeasonAgeAssignment
from swimresults.shared.historical_standards import HistoricalAgeGroup, HistoricalSwimContext, StandardsEdition
from swimresults.shared.paths import HISTORICAL_STANDARDS_PATH, DEFAULT_STANDARDS_DB_PATH
from swimresults.shared.season import CourseSeason

from tests._test_data import (
    MeetReference, SwimResult, connect_test_db, replace_swimmer_results,
)
from tests import test_championship_age_integration as championship_fixtures


@pytest.fixture
def historical_swimmer():
    fixture = championship_fixtures.ChampionshipAgeIntegrationTests()
    fixture.setUp()
    connection = connect_test_db(fixture.db_path)
    result = SwimResult(
        1, 1, "Historic Invite", "2024-03-18", 27, 9, "10 & under",
        "1|100|Y|1", "100 Y Free", "Y", 100, "1", 1, "Finals",
        "1:01.10", 61.1, "1", None, None, "https://example.test/result",
        "https://example.test/results",
    )
    replace_swimmer_results(
        connection, swimmer_id=1, swimmer_age=9,
        meets=[MeetReference(1, 1, result.meet_name, result.meet_date, "", result.source_url)],
        results=[result], synced_at="2026-11-03T00:00:00+00:00",
    )
    connection.commit()
    connection.close()
    yield fixture, result
    fixture.tearDown()


def test_official_history_exposes_recorded_age_saved_group_and_edition(historical_swimmer):
    fixture, _ = historical_swimmer
    response = fixture.client.get(
        "/club/fmc/api/v1/athletes/1?include=history,standards&course=Y&event_name=100%20Y%20Free"
    )
    assert response.status_code == 200
    data = response.json["data"]
    row = data["results"][0]
    assert row["swimmer_age"] == 9
    assert row["time_seconds"] == 61.1
    assert row["age_group"] == "10 & under"
    assert row["standard_label"] == "AAA"
    assert row["standards_basis"]["age_group"] == "9 & under"
    assert row["standards_basis"]["group_age"] == 8
    assert row["standards_basis"]["assignment_source"] == "saved"
    assert row["standards_basis"]["national"]["source_season"] == "2021-2024"
    assert data["history"]["swims"][0]["standard_label"] == "AAA"


def historical_row(**changes):
    return {"meet_date": "2024-03-18", "swimmer_age": 9, "event_course": "Y",
            "event_distance": 100, "event_stroke": "1", "time_seconds": 61.1, **changes}


def classify_saved(row, group_age=9):
    context = HistoricalSwimContext.from_result(row)
    if context.course_season and group_age is not None:
        assignment = SeasonAgeAssignment.resolve(context.course_season, None, group_age)
        context = replace(context, age_group=HistoricalAgeGroup.resolve(context.course_season, assignment))
    return classify_historical_swim(row, "F", context=context)


@pytest.mark.parametrize("day,edition,label", [
    ("2016-08-31", "2013-2016", "AAAA"),
    ("2016-09-01", "2017-2020", "AAA"),
    ("2016-09-02", "2017-2020", "AAA"),
    ("2020-08-31", "2017-2020", "AAA"),
    ("2020-09-01", "2021-2024", "AAA"),
    ("2020-09-02", "2021-2024", "AAA"),
    ("2024-08-31", "2021-2024", "AAA"),
    ("2024-09-01", "2024-2028", "AAAA"),
    ("2024-09-02", "2024-2028", "AAAA"),
])
def test_national_edition_transition_uses_swim_date(day, edition, label):
    result = classify_saved(historical_row(meet_date=day))
    assert result["standard_label"] == label
    assert result["standards_basis"]["national"]["source_season"] == edition


@pytest.mark.parametrize("course,seconds", [("Y", 64.19), ("S", 70.89), ("M", 70.89), ("L", 73.09)])
def test_historical_rating_uses_actual_pool_course_and_retains_equal_cuts(course, seconds):
    result = classify_saved(historical_row(event_course=course, time_seconds=seconds))
    assert result["standard_label"] == "AAA"


@pytest.mark.parametrize("change", ["cut", "overlapping_edition", "overlapping_illinois_edition"])
def test_runtime_rejects_corrupted_or_overlapping_historical_editions(change, tmp_path, monkeypatch):
    from swimresults.results.standards import history

    archive = json.loads(HISTORICAL_STANDARDS_PATH.read_text())
    if change == "cut":
        archive["editions"][0]["rows"][0][-1] = 1.0
    else:
        original = next(edition for edition in archive["editions"] if edition["family"] == ("illinois" if change == "overlapping_illinois_edition" else "national"))
        duplicate = dict(original, source="overlapping_edition")
        archive["editions"].append(duplicate)
    path = tmp_path / "changed-history.json"
    path.write_text(json.dumps(archive))
    monkeypatch.setattr(history, "HISTORICAL_STANDARDS_PATH", path)
    history._load_published_editions.cache_clear()
    try:
        with pytest.raises(ValueError, match="checksum mismatch|Overlapping standards editions"):
            history.published_editions()
    finally:
        history._load_published_editions.cache_clear()


def test_concurrent_first_reads_share_the_published_archive(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier, Event

    from swimresults.results.standards import history

    start = Barrier(4)
    reading, release = Event(), Event()
    reads = []

    class ArchivePath:
        def read_text(self):
            reads.append(True)
            reading.set()
            assert release.wait(10)
            return HISTORICAL_STANDARDS_PATH.read_text()

    def load(_):
        start.wait(timeout=10)
        return history.published_editions()

    monkeypatch.setattr(history, "HISTORICAL_STANDARDS_PATH", ArchivePath())
    history._load_published_editions.cache_clear()
    try:
        with ThreadPoolExecutor(max_workers=4) as workers:
            futures = [workers.submit(load, worker) for worker in range(4)]
            try:
                assert reading.wait(10)
            finally:
                release.set()
            archives = [future.result(timeout=10) for future in futures]
        assert len(reads) == 1
        assert all(archive is archives[0] for archive in archives)
    finally:
        history._load_published_editions.cache_clear()


@pytest.mark.parametrize("day,cut,qualified", [
    ("2024-08-31", "0:30.89", False),
    ("2024-09-01", "0:34.89", True),
    ("2024-09-02", "0:34.89", True),
    ("2025-08-31", "0:34.89", True),
    ("2025-09-01", "0:33.29", False),
    ("2025-09-02", "0:33.29", False),
    ("2026-08-31", "0:33.29", False),
    ("2026-09-01", "0:33.19", False),
    ("2026-09-02", "0:33.19", False),
])
def test_illinois_annual_editions_preserve_original_age_scopes(day, cut, qualified):
    result = classify_saved(historical_row(meet_date=day, event_distance=50, time_seconds=34))
    assert result["age_group_cut"] == cut
    assert result["age_group_qualified"] is qualified


@pytest.mark.parametrize("age", [15, 16, 17, 18])
def test_historical_senior_qualification_uses_published_senior_age_scope(age):
    result = classify_saved(historical_row(meet_date="2026-03-18", swimmer_age=age, time_seconds=53.39), age)
    assert [(cut["meet_level"], cut["time"], cut["qualified"]) for cut in result["senior_cuts"]] == [
        ("winter_senior_regional", "59.09", True), ("winter_senior_champs", "53.39", True),
    ]
    assert {edition["source_season"] for edition in result["standards_basis"]["illinois"]} == {"2025-2026"}


@pytest.mark.parametrize("changes", [
    {"meet_date": None}, {"meet_date": "not-a-date"}, {"meet_date": "2000-01-01"},
    {"meet_date": "2030-01-01"},
    {"flags": "DQ"}, {"time_seconds": 0},
])
def test_unavailable_or_ineligible_history_never_uses_current_fallback(changes):
    result = classify_saved(historical_row(**changes, current_swimmer_age=17, competition_age=17))
    assert result["standard_label"] is None
    assert not result["age_group_qualified"]
    assert not result["regional_qualified"]


@pytest.mark.parametrize("recorded_age", [None, -1, 10])
def test_saved_age_group_supplies_the_cut_even_with_missing_or_different_recorded_age(recorded_age):
    row = historical_row(meet_date="2026-03-01", swimmer_age=recorded_age, time_seconds=65)
    assert classify_saved(row, group_age=11)["standard_label"] == "BB"
    unavailable = classify_saved(row, group_age=None)
    assert unavailable["standard_label"] is None
    assert unavailable["standards_basis"]["age_group"] is None


@pytest.mark.parametrize("day,season", [
    ("2026-03-30", CourseSeason(29, "short")),
    ("2026-03-31", CourseSeason(29, "short")),
    ("2026-04-01", CourseSeason(29, "long")),
    ("2026-04-02", CourseSeason(29, "long")),
    ("2026-08-30", CourseSeason(29, "long")),
    ("2026-08-31", CourseSeason(29, "long")),
    ("2026-09-01", CourseSeason(30, "short")),
    ("2026-09-02", CourseSeason(30, "short")),
])
def test_swim_date_selects_assignment_across_calendar_boundaries(day, season):
    context = HistoricalSwimContext.from_result(historical_row(meet_date=day, season_id=27))
    assert context.course_season == season
    stale = SeasonAgeAssignment.resolve(CourseSeason(27, "short"), None, 9)
    assert HistoricalAgeGroup.resolve(season, stale) is None
    derived = HistoricalAgeGroup.resolve(season, stale, "2014-04-05")
    assert derived.source == "derived"
    assert derived.membership.age == (11 if season == CourseSeason(29, "short") else 12)


def test_edition_and_returned_metadata_cannot_rewrite_historical_lookup():
    edition = StandardsEdition("source", "national", "2021-2024", "https://example.test", 24, 27)
    with pytest.raises(FrozenInstanceError):
        edition.applies_through_season = 33
    result = classify_saved(historical_row())
    result["standards_basis"]["national"]["source_season"] = "changed"
    result["age_group_appearance"]["color"] = "#ffffff"
    again = classify_saved(historical_row())
    assert again["standards_basis"]["national"]["source_season"] == "2021-2024"
    assert again["age_group_appearance"]["color"] is None


def test_published_context_shares_archive_rows_and_preserves_publisher_age_scopes():
    from swimresults.results.standards.history import published_context_rows, published_editions, published_season_rows
    from swimresults.shared.season import meet_season_id_for_date

    season_id = meet_season_id_for_date(date(2024, 3, 18))
    dimensions = ("Female", "100 FR", "SCY")
    archived = [
        row for edition, index in published_editions()
        if edition.applicability.contains(season_id)
        for row in index.get(dimensions, ())
    ]
    rows, _ = published_context_rows(season_id, 11, *dimensions)
    national = next(row for row in rows if row["family"] == "national" and row["standard"] == "AA")
    assert any(row is national for row in archived)
    assert any(row is national for row in published_season_rows(season_id))
    with pytest.raises(TypeError):
        national["seconds"] = 0
    assert any(row["family"] == "illinois" and row["age_group"] == "11-12" for row in archived)
    assert {row["age_group"] for row in rows if row["family"] == "illinois"} == {"11"}


def stored_facts(path):
    with sqlite3.connect(path) as connection:
        return {table: connection.execute(f"SELECT * FROM {table} ORDER BY 1,2").fetchall()
                for table in ("result_facts", "result_sources", "meet_participants", "canonical_meets")}


def detail_row(fixture, query=""):
    response = fixture.client.get("/club/fmc/api/v1/athletes/1?include=history,standards" + query)
    assert response.status_code == 200
    return response.json["data"]


def test_sheet_and_workbook_apply_current_group_to_previous_best_without_changing_history(historical_swimmer):
    fixture, original = historical_swimmer
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    result = replace(
        original, meet_id=80, meet_name="Before the birthday", meet_date="2026-03-01",
        season_id=29, swimmer_age=10, event_age="0-109", time_text="1:05.00",
        time_seconds=65, source_url="age-group-regression",
    )
    previous_best = replace(
        original, meet_id=79, meet_name="Previous season", meet_date="2025-03-02",
        season_id=28, swimmer_age=9, time_text="1:04.00", time_seconds=64,
        source_url="previous-best-regression",
    )
    replace_swimmer_results(
        connection, swimmer_id=1, swimmer_age=10,
        meets=[
            MeetReference(1, row.meet_id, row.meet_name, row.meet_date, "", row.source_url)
            for row in (original, previous_best, result)
        ],
        results=[original, previous_best, result], synced_at="2026-11-03",
    )
    connection.commit()
    before = stored_facts(fixture.db_path)

    data = detail_row(fixture, "&roster_key=27:short&course=Y&event_name=100%20Y%20Free")
    row = next(row for row in data["results"] if row["meet_id"] == 80)
    chart = next(row for row in data["history"]["swims"] if row["meet_id"] == 80)
    assert (row["swimmer_age"], row["standard_label"], row["age_group_cut"]) == (10, "BB", "1:03.79")
    assert (chart["swimmer_age"], chart["standard_label"]) == (10, "BB")
    assert row["standards_basis"]["age_group"] == "11"
    assert row["standards_basis"]["roster_key"] == "29:short"
    assert row["standards_basis"]["group_basis_date"] == "2026-03-12"
    historical_best = next(row for row in data["results"] if row["meet_id"] == 79)
    assert (historical_best["standard_label"], historical_best["swimmer_age"]) == ("AAA", 9)

    upsert_identity_profile(connection, 1, first_name="Alice", last_name="Example", preferred_name="",
                            birth_date="2010-03-08", updated_at="2026-11-03")
    connection.commit()
    response = fixture.client.get("/club/fmc/api/v1/reports/group-times?season=29:Y&gender=F&age_group=11")
    assert response.status_code == 200
    payload = response.json["data"]
    athlete = next(row for row in payload["athletes"] if row["swimmer_id"] == 1)
    assert athlete["competition_age"] == 11
    cell = next(meet["cells"]["100 FR"] for meet in athlete["meets"] if meet["meet_id"] == 80)
    assert cell["standards_basis"] == {"kind": "current_comparison"}
    assert (cell["standard_label"], cell["regional_cut"], cell["age_group_qualified"]) == ("BB", "1:08.69", False)
    best = athlete["previous_best"]["100 FR"]
    assert (best["time_text"], best["meet_date"], best["standard_label"]) == ("1:04.00", "2025-03-02", "BB")
    assert best["standard_seconds"] == 69.39
    assert best["next_standard"] == {"label": "A", "seconds": 63.99}
    assert best["standard_appearance"]["color"] == "#fff2cc"
    assert best["standards_basis"] == {"kind": "current_comparison"}
    csv = render_current_view_csv(payload)
    assert b"1:05.00" in csv and b"1:04.00" in csv
    workbook = load_workbook(BytesIO(render_xlsx_export(build_export_sheets(connection, season_id=29, course_code="Y"))))
    sheet_rows = iter(workbook["Girls 11"].rows)
    header = next(row for row in sheet_rows if row[0].value == "Athlete")
    event_column = next(index for index, cell in enumerate(header) if cell.value == "100 FR")
    times = {
        row[1].value: (row[event_column].value, row[event_column].fill.fgColor.rgb)
        for row in sheet_rows if row[event_column].value in ("1:04.00", "1:05.00")
    }
    assert times == {"Previous Best": ("1:04.00", "00fff2cc"), "Before the birthday": ("1:05.00", "00fff2cc")}
    assert stored_facts(fixture.db_path) == before
    connection.close()


def test_historical_facts_and_rating_survive_aging_rosters_edits_refresh_and_reads(historical_swimmer, tmp_path):
    fixture, _ = historical_swimmer
    before = stored_facts(fixture.db_path)
    original = detail_row(fixture)["results"][0]
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    upsert_identity_profile(connection, 1, first_name="Alice", last_name="Example", preferred_name="",
                            birth_date="2010-03-08", updated_at="2026-11-03")
    roster_id = create_or_update_season_roster(connection, season_id=27, course_type="short", timestamp="2026-11-03", actor="test")
    upsert_roster_member(connection, team_roster_id=roster_id, swimmer_id=1, eligibility_age=13, timestamp="2026-11-03", actor="test")
    connection.commit()
    club_id = connection.execute("SELECT club_id FROM clubs WHERE slug='fmc'").fetchone()[0]
    refresh_club_ages(connection, club_id, instant=datetime(2027, 3, 9, 12, tzinfo=UTC))
    comparison_band = detail_row(fixture)["results"][0]["current_comparison"]["age_group"]
    custom = save_standard_set(connection, {"name": "Current club cut", "tables": [{
        "age_group": comparison_band, "gender": "F", "course": "SCY",
        "rows": [{"label": "Club goal", "times": {"100 FR": "1:01.10"}}],
    }]})
    connection.close()
    after = detail_row(fixture, "&roster_key=27:short&season_key=27:short")
    assert after["results"][0]["current_comparison"]["standard_label"] == "Club goal"
    assert [badge["label"] for badge in after["results"][0]["current_comparison"]["club_achievements"]] == ["Club goal"]
    for key in ("swimmer_age", "meet_date", "time_seconds", "time_text", "age_group", "standard_label", "standard_appearance", "standards_basis"):
        assert after["results"][0][key] == original[key], key
    assert after["history"]["swims"][0]["standard_label"] == "AAA"
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    save_standard_set(connection, {"revision": custom["revision"], "enabled": False}, standard_set_id=custom["standard_set_id"], action="apply")
    refresh_path = tmp_path / "reference.sqlite"
    with sqlite3.connect(DEFAULT_STANDARDS_DB_PATH) as source, sqlite3.connect(refresh_path) as target:
        source.backup(target)
        target.execute("UPDATE time_standards SET seconds=1,time='1.00'")
        target.commit()
    copy_reference(connection, refresh_path)
    connection.commit()
    for collection in list_standard_sets(connection):
        if collection["reference_source"]:
            save_standard_set(connection, {"revision": collection["revision"], "enabled": False},
                              standard_set_id=collection["standard_set_id"], action="apply")
    connection.close()
    after = detail_row(fixture)
    assert after["results"][0]["standard_label"] == "AAA"
    assert after["results"][0]["standards_basis"] == original["standards_basis"]
    assert after["history"]["national_standards"] == []
    assert after["history"]["swims"][0]["standard_label"] == "AAA"
    assert stored_facts(fixture.db_path) == before


def test_archived_editions_cannot_be_changed_or_removed():
    archive = json.loads(HISTORICAL_STANDARDS_PATH.read_text())
    assert archive["columns"] == ["age_group", "gender", "event", "course", "standard", "meet_level", "time", "seconds"]
    expected = json.loads((Path(__file__).parent / "fixtures" / "standards_history_fingerprints.json").read_text())
    actual = {edition["source"]: hashlib.sha256(json.dumps(edition, sort_keys=True).encode()).hexdigest()
              for edition in archive["editions"]}
    for source, fingerprint in expected.items():
        assert actual.get(source) == fingerprint, f"Published historical edition changed: {source}"


def test_real_birthday_refresh_never_changes_recorded_swim_age_or_rating(historical_swimmer):
    fixture, _ = historical_swimmer
    before = stored_facts(fixture.db_path)
    original = detail_row(fixture)["results"][0]
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    club_id = connection.execute("SELECT club_id FROM clubs WHERE slug='fmc'").fetchone()[0]
    year = max(2027, date.today().year + 1)
    for day, expected_age in ((7, year - 2015 - 1), (8, year - 2015), (9, year - 2015)):
        refresh_club_ages(connection, club_id, instant=datetime(year, 3, day, 12, tzinfo=UTC))
        assert connection.execute("SELECT swimmer_age FROM swimmers WHERE swimmer_id=1").fetchone()[0] == expected_age
        result = detail_row(fixture)["results"][0]
        for key in ("swimmer_age", "meet_date", "time_text", "time_seconds", "standard_label", "standards_basis"):
            assert result[key] == original[key], key
        assert stored_facts(fixture.db_path) == before
    connection.close()


def test_group_csv_and_workbook_use_selected_season_cuts_without_mutating_facts(historical_swimmer):
    fixture, _ = historical_swimmer
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    roster_id = create_or_update_season_roster(connection, season_id=27, course_type="short", timestamp="2026-11-03", actor="test")
    upsert_roster_member(connection, team_roster_id=roster_id, swimmer_id=1, eligibility_age=9, timestamp="2026-11-03", actor="test")
    connection.commit()
    before = stored_facts(fixture.db_path)
    with fixture.app.test_request_context("/club/fmc/"):
        payload = build_spreadsheet_payload(connection, season_id="27", course="Y", gender="F", age_group="9 & under")
        swimmer = next(row for row in payload["athletes"] if row["swimmer_id"] == 1)
        cell = next(meet["cells"]["100 FR"] for meet in swimmer["meets"] if "100 FR" in meet["cells"])
        assert cell["standard_label"] == "AAA"
        assert cell["standards_basis"] == {"kind": "current_comparison"}
        assert b"1:01.10" in render_current_view_csv(payload)
        sheets = build_export_sheets(connection, season_id=27, course_code="Y")
        workbook = load_workbook(BytesIO(render_xlsx_export(sheets)))
        swims = [cell for sheet in workbook for row in sheet for cell in row if str(cell.value) == "1:01.10"]
        assert swims
        assert all(cell.fill.fgColor.rgb == "00d9d2e9" for cell in swims)
    connection.close()
    assert stored_facts(fixture.db_path) == before
