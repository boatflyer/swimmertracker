from dataclasses import replace
from pathlib import Path
import sqlite3

import pytest

from swimresults.imports.models import ParsedAthlete
from swimresults.imports.normalization import build_member_key
from swimresults.imports.repository import create_import_swimmer, save_identity_alias, upsert_identity_profile
from swimresults.imports.service import preview_meet_file, resolve_import_athlete
from swimresults.athletes.rosters.service import archive_swimmer
from tests._test_data import init_db


@pytest.fixture
def connection():
    database = sqlite3.connect(":memory:")
    database.row_factory = sqlite3.Row
    init_db(database)
    yield database
    database.close()


def athlete(**changes):
    return replace(ParsedAthlete(
        source_file="synthetic.hy3", line_number=1, gender="F", source_member_number="1",
        last_name="Smith", first_name="Elizabeth", preferred_name="", middle_initial="",
        age=12, usaswimming_id=None, dob="2014-01-01", team_code="FMC", raw_record="",
    ), **changes)


def add_swimmer(connection, swimmer):
    swimmer_id = create_import_swimmer(connection, swimmer,
        source_url=f"synthetic://{swimmer.source_member_number}", imported_at="2026-09-06")[0]
    upsert_identity_profile(connection, swimmer_id, first_name=swimmer.first_name,
        last_name=swimmer.last_name, preferred_name=swimmer.preferred_name,
        birth_date=swimmer.dob, updated_at="2026-09-06")
    return swimmer_id


def remember(connection, swimmer, swimmer_id, *, decision="match", source_kind="hy3"):
    save_identity_alias(connection, source_kind=source_kind, source_key=build_member_key(swimmer),
        decision=decision, swimmer_id=swimmer_id, source_name="Elizabeth Smith",
        source_gender=swimmer.gender, source_birth_date=swimmer.dob, source_team_code="FMC",
        created_at="2026-09-06", created_by="test")


def preview(connection, swimmer, suffix="hy3"):
    return preview_meet_file(Path(f"synthetic.{suffix}"), connection,
        allowed_team_codes={"FMC"}, parsed=([swimmer], None, []), source_hash="synthetic")


@pytest.mark.parametrize("suffix,source_kind", [("hy3", "hy3"), ("mdb", "meet_manager")])
@pytest.mark.parametrize("method", ["saved", "ignore", "usa_id", "exact", "preferred"])
def test_reliable_matches_skip_fuzzy_search(connection, monkeypatch, suffix, source_kind, method):
    incoming = athlete(usaswimming_id="S0000000000001" if method == "usa_id" else None)
    stored = replace(incoming, preferred_name="Liz" if method == "preferred" else "")
    swimmer_id = add_swimmer(connection, stored)
    add_swimmer(connection, athlete(first_name="Elisabeth", source_member_number="2"))
    if method in {"saved", "ignore"}:
        remember(connection, incoming, swimmer_id if method == "saved" else None,
                 decision="match" if method == "saved" else "ignore", source_kind=source_kind)
    if method == "preferred":
        incoming = replace(incoming, first_name="Liz")

    def unexpected_fuzzy(*args, **kwargs):
        pytest.fail("A reliable identity should not require fuzzy comparisons")

    monkeypatch.setattr("swimresults.imports.service.SequenceMatcher", unexpected_fuzzy)
    row = preview(connection, incoming, suffix)["review_rows"][0]
    assert row["default_decision"] == ("ignore" if method == "ignore" else f"match:{swimmer_id}")
    if method != "ignore":
        assert row["matched_swimmer"]["swimmer_id"] == swimmer_id


@pytest.mark.parametrize("conflict", [{"dob": "2013-01-01"}, {"gender": "M"}])
def test_exact_name_index_keeps_identity_filters(connection, conflict):
    excluded_id = add_swimmer(connection, athlete(**conflict))
    compatible_id = add_swimmer(connection, athlete(source_member_number="2"))
    row = preview(connection, athlete())["review_rows"][0]
    assert row["default_decision"] == f"match:{compatible_id}"
    assert excluded_id not in [candidate["swimmer_id"] for candidate in row["candidates"]]


def test_duplicate_exact_names_are_not_automatically_linked(connection):
    first = add_swimmer(connection, athlete())
    second = add_swimmer(connection, athlete(source_member_number="2"))
    row = preview(connection, athlete(team_code="UN0"))["review_rows"][0]
    assert row["default_decision"] == ""
    assert row["matched_swimmer"] is None
    assert {candidate["swimmer_id"] for candidate in row["candidates"]} == {first, second}


def test_fuzzy_match_remains_a_suggestion(connection):
    swimmer_id = add_swimmer(connection, athlete())
    row = preview(connection, athlete(first_name="Elisabeth", team_code="UN0"))["review_rows"][0]
    assert row["default_decision"] == ""
    assert row["matched_swimmer"] is None
    assert row["candidates"][0]["swimmer_id"] == swimmer_id
    assert row["candidates"][0]["exact"] is False


@pytest.mark.parametrize("use_id", [False, True])
def test_unaffiliated_exact_identity_still_needs_review(connection, use_id):
    incoming = athlete(usaswimming_id="S0000000000001" if use_id else None, team_code="UN0")
    swimmer_id = add_swimmer(connection, incoming)
    row = preview(connection, incoming)["review_rows"][0]
    assert row["default_decision"] == ""
    assert row["matched_swimmer"]["swimmer_id"] == swimmer_id


def test_saved_decision_precedes_id_and_exact_name(connection):
    incoming = athlete(usaswimming_id="S0000000000001")
    add_swimmer(connection, incoming)
    chosen_id = add_swimmer(connection, athlete(first_name="Liz", source_member_number="2"))
    remember(connection, incoming, chosen_id)
    row = preview(connection, incoming)["review_rows"][0]
    assert row["default_decision"] == f"match:{chosen_id}"
    assert row["match_reason"] == "previously confirmed"


@pytest.mark.parametrize("method", ["saved", "usa_id", "exact"])
def test_conflicting_birth_date_requires_review_and_match_keeps_profile(connection, method):
    incoming = athlete(usaswimming_id="S0000000000001" if method == "usa_id" else None)
    swimmer_id = add_swimmer(connection, replace(incoming, dob="2011-01-01"))
    if method == "saved":
        remember(connection, incoming, swimmer_id)

    result = preview(connection, incoming)
    row, = result["attention_rows"]
    assert row["birthdate_conflict"] is True
    assert row["default_decision"] == ""
    match = row["matched_swimmer"] or row["candidates"][0]
    assert match["swimmer_id"] == swimmer_id
    options = {"mode": "club", "imported_at": "2026-12-05", "actor": "coach"}
    assert resolve_import_athlete(connection, incoming, decision="", **options).status == "unresolved"
    assert resolve_import_athlete(connection, incoming, decision=f"match:{swimmer_id}", **options).swimmer_id == swimmer_id
    assert connection.execute(
        "SELECT birth_date FROM swimmer_identity_profiles WHERE swimmer_id=?", (swimmer_id,),
    ).fetchone()[0] == "2011-01-01"
    assert connection.execute(
        "SELECT COUNT(*) FROM swimmers",
    ).fetchone()[0] == 1


def test_exact_alias_names_for_one_swimmer_are_deduplicated(connection):
    incoming = athlete(preferred_name="Liz")
    swimmer_id = add_swimmer(connection, incoming)
    row = preview(connection, incoming)["review_rows"][0]
    assert row["default_decision"] == f"match:{swimmer_id}"
    assert len(row["candidates"]) == 1


def test_external_unrecognized_swimmer_is_excluded(connection):
    add_swimmer(connection, athlete())
    result = preview(connection, athlete(first_name="Elisabeth", team_code="OTHER"))
    assert result["review_rows"] == []
    assert result["other_team_ignored_count"] == 1


@pytest.mark.parametrize("saved", [False, True])
def test_archived_swimmer_is_not_suggested_or_linked(connection, saved):
    incoming = athlete()
    swimmer_id = add_swimmer(connection, incoming)
    if saved:
        remember(connection, incoming, swimmer_id)
    connection.commit()
    assert archive_swimmer(connection, swimmer_id, actor="test")
    row = preview(connection, incoming)["review_rows"][0]
    assert not row["default_decision"].startswith("match:")
    assert row["matched_swimmer"] is None
    assert row["candidates"] == []
