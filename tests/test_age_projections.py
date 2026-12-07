import pytest
from datetime import UTC, date, datetime
from unittest.mock import patch

from swimresults.shared.ages import (
    CurrentAge,
    SeasonAgeAssignment,
    age_day,
    next_age_boundary,
)
from swimresults.shared.championship_calendar import (
    AgeContextResolver,
    contexts_for_age_groups,
)
from swimresults.shared.season import CourseSeason


def test_fixed_offset_boundary_and_leap_policy():
    for month in (1, 7):
        before = datetime(2026, month, 17, 4, 59, 59, tzinfo=UTC)
        after = datetime(2026, month, 17, 5, tzinfo=UTC)
        assert age_day(before) == date(2026, month, 16)
        assert age_day(after) == date(2026, month, 17)
        assert next_age_boundary(before) == after
        assert CurrentAge.calculate(f"2016-{month:02}-17", 3, age_day(before)).age == 9
        assert CurrentAge.calculate(f"2016-{month:02}-17", 3, age_day(after)).age == 10
    assert CurrentAge.calculate(
        "2016-02-29", 1, date(2027, 2, 28)
    ).next_refresh_on == date(2027, 3, 1)
    assert CurrentAge.calculate("2016-02-29", 1, date(2027, 3, 1)).age == 11
    assert CurrentAge.calculate("2016-02-29", 1, date(2028, 2, 29)).age == 12
    assert CurrentAge.calculate("bad", 12, date(2026, 1, 1)).source == "imported_age"
    assert CurrentAge.calculate(None, None, date(2026, 1, 1)).next_refresh_on is None
    assert CurrentAge.calculate("2027-01-01", 12, date(2026, 1, 1)).source == "unknown"


def test_explicit_season_assignment_preserves_staggered_memberships_and_basis():
    winter = SeasonAgeAssignment.resolve(CourseSeason(29, "short"), "2015-03-08", 10)
    summer = SeasonAgeAssignment.resolve(CourseSeason(29, "long"), "2015-03-08", 10)
    assert winter.groups == ("10", "11")
    assert summer.groups == ("11",)
    assert [m.basis_date for m in winter.memberships] == ["2026-03-07", "2026-03-12"]
    assert winter == SeasonAgeAssignment.from_json(winter.to_json())
    assert winter.metadata()["current_groups"] == ["10", "11"]
    assert (
        SeasonAgeAssignment.resolve(CourseSeason(29, "short"), None, None).groups == ()
    )
    assert SeasonAgeAssignment.resolve(CourseSeason(29, "short"), None, 14).groups == (
        "14",
    )
    assert (
        SeasonAgeAssignment.resolve(CourseSeason(30, "short"), "2015-03-08", 10).groups
        != winter.groups
    )


def test_competition_resolver_evaluates_distinct_complete_tuples_once():
    from swimresults.shared.championship_calendar import age_for_context

    contexts = contexts_for_age_groups(("10", "11"), course="Y", cycle_year=2026)
    resolver = AgeContextResolver()
    with patch(
        "swimresults.shared.championship_calendar.age_for_context",
        wraps=age_for_context,
    ) as evaluate:
        for _ in range(20):
            resolved = resolver.resolve("2015-03-08", 10, contexts)
            assert resolved.metadata()["current_groups"] == ["10", "11"]
            assert resolved.standards_age == 11
            resolved.metadata()["current_groups"].clear()
        assert evaluate.call_count == 2
        resolver.resolve("2015-03-08", 10, tuple(reversed(contexts)))
        assert evaluate.call_count == 4


def _age_database(tmp_path, month=1):
    import sqlite3
    from tests._test_data import init_db

    path = tmp_path / "ages.sqlite"
    c = sqlite3.connect(path)
    c.row_factory = sqlite3.Row
    init_db(c)
    c.execute(
        "INSERT INTO swimmers(swimmer_id,name,gender,swimmer_age,roster_page,roster_url,swimmer_url,last_seen_at) VALUES (1,'Birthday','M',3,0,'manual://1','manual://1','2026-01-01')"
    )
    with patch(
        "swimresults.platform.age_functions.age_day", return_value=date(2026, month, 16)
    ):
        c.execute(
            "INSERT INTO swimmer_identity_profiles(swimmer_id,birth_date,updated_at) VALUES (1,?,?)",
            (f"2015-{month:02}-17", f"2026-{month:02}-16"),
        )
    c.execute(
        "INSERT INTO team_rosters(team_roster_id,name,roster_kind,season_id,course_type,owner_only,created_at,created_by,updated_at,updated_by) VALUES (2,'Season','seasonal',29,'short',0,'2026-01-01','test','2026-01-01','test')"
    )
    c.execute(
        "INSERT INTO team_roster_members(team_roster_id,swimmer_id,added_at,added_by,updated_at,updated_by,eligibility_age) VALUES (2,1,'2026-01-16','test','2026-01-16','test',9)"
    )
    c.commit()
    return path, c


@pytest.mark.parametrize("month", (1, 7))
def test_daily_refresh_exact_age_atomic_marker_and_retained_assignment(tmp_path, month):
    from swimresults.athletes.profiles.ages.service import refresh_club_ages

    path, c = _age_database(tmp_path, month)
    club = c.execute("SELECT club_id FROM current_club").fetchone()[0]
    saved = tuple(c.execute("SELECT * FROM season_age_assignments").fetchone())
    assert c.execute("SELECT swimmer_age FROM swimmers").fetchone()[0] == 10
    assert (
        refresh_club_ages(
            c, club, instant=datetime(2026, month, 17, 4, 59, 59, tzinfo=UTC)
        )
        == 0
    )
    assert c.execute("SELECT swimmer_age FROM swimmers").fetchone()[0] == 10
    assert (
        refresh_club_ages(c, club, instant=datetime(2026, month, 17, 5, tzinfo=UTC))
        == 1
    )
    assert tuple(
        c.execute(
            "SELECT swimmer_age,age_calculated_on,next_age_refresh_on,age_source FROM swimmers"
        ).fetchone()
    ) == (11, f"2026-{month:02}-17", f"2027-{month:02}-17", "dob")
    assert (
        refresh_club_ages(c, club, instant=datetime(2026, month, 17, 6, tzinfo=UTC))
        == 0
    )
    assert tuple(c.execute("SELECT * FROM season_age_assignments").fetchone()) == saved
    assert (
        c.execute("SELECT eligibility_age FROM team_roster_members").fetchone()[0] == 9
    )
    c.execute("DELETE FROM team_roster_members WHERE swimmer_id=1")
    c.execute(
        "INSERT INTO team_roster_members(team_roster_id,swimmer_id,added_at,added_by,updated_at,updated_by,eligibility_age) VALUES (2,1,'2026-04-01','test','2026-04-01','test',15)"
    )
    assert tuple(c.execute("SELECT * FROM season_age_assignments").fetchone()) == saved
    c.commit()
    assert (
        refresh_club_ages(c, club, instant=datetime(2030, month, 18, 5, tzinfo=UTC))
        == 1
    )
    assert c.execute("SELECT swimmer_age FROM swimmers").fetchone()[0] == 15
    c.close()


def test_dob_correction_and_stale_import_leave_saved_season_unchanged(tmp_path):
    _, c = _age_database(tmp_path)
    saved = tuple(c.execute("SELECT * FROM season_age_assignments").fetchone())
    with patch(
        "swimresults.platform.age_functions.age_day", return_value=date(2026, 1, 17)
    ):
        c.execute("UPDATE swimmers SET swimmer_age=4 WHERE swimmer_id=1")
        assert c.execute("SELECT swimmer_age FROM swimmers").fetchone()[0] == 11
        c.execute(
            "UPDATE swimmer_identity_profiles SET birth_date='2014-01-17' WHERE swimmer_id=1"
        )
        assert c.execute("SELECT swimmer_age FROM swimmers").fetchone()[0] == 12
        c.execute(
            "UPDATE swimmer_identity_profiles SET birth_date='invalid' WHERE swimmer_id=1"
        )
        assert tuple(
            c.execute(
                "SELECT swimmer_age,age_source,next_age_refresh_on FROM swimmers"
            ).fetchone()
        ) == (4, "imported_age", None)
    assert tuple(c.execute("SELECT * FROM season_age_assignments").fetchone()) == saved
    c.close()


def test_refresh_rollback_retry_and_concurrent_workers(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    import sqlite3
    import pytest
    from swimresults.athletes.profiles.ages.service import (
        refresh_club_ages,
        refresh_due_ages,
    )

    path, c = _age_database(tmp_path)
    club = c.execute("SELECT club_id FROM current_club").fetchone()[0]
    c.execute(
        "CREATE TRIGGER fail_age_marker BEFORE UPDATE ON club_age_refresh_state BEGIN SELECT RAISE(ABORT,'retry'); END"
    )
    c.commit()
    with pytest.raises(sqlite3.IntegrityError, match="retry"):
        refresh_club_ages(c, club, instant=datetime(2026, 1, 17, 5, tzinfo=UTC))
    assert c.execute("SELECT swimmer_age FROM swimmers").fetchone()[0] == 10
    c.execute("DROP TRIGGER fail_age_marker")
    c.commit()
    c.close()
    with ThreadPoolExecutor(max_workers=2) as pool:
        counts = list(
            pool.map(
                lambda _: refresh_due_ages(
                    path, instant=datetime(2026, 1, 17, 5, tzinfo=UTC)
                ),
                range(2),
            )
        )
    assert sorted(counts) == [0, 1]
    with sqlite3.connect(path) as c:
        assert c.execute("SELECT swimmer_age FROM club_athletes").fetchone()[0] == 11
        assert (
            c.execute("SELECT completed_on FROM club_age_refresh_state").fetchone()[0]
            == "2026-01-17"
        )


def test_roster_reads_use_saved_projections_without_calculation_or_writes(tmp_path):
    from swimresults.athletes.profiles.service import roster_swimmers
    from swimresults.athletes.service import fetch_swimmer_summaries

    _, c = _age_database(tmp_path)
    statements = []
    c.set_trace_callback(statements.append)
    with patch(
        "swimresults.shared.championship_calendar.age_for_context",
        side_effect=AssertionError("read-time championship work"),
    ):
        with patch.object(
            CurrentAge,
            "calculate",
            side_effect=AssertionError("read-time birthday work"),
        ):
            roster = roster_swimmers(c, season_id=29, course_type="short")
            summaries = fetch_swimmer_summaries(
                c, season_key="29:short", age_group="11"
            )
    assert [row["swimmer_id"] for row in roster] == [1]
    assert [row["swimmer_id"] for row in summaries] == [1]
    assert roster[0]["current_groups"] == summaries[0]["current_groups"] == ["11"]
    assert not any(
        sql.lstrip().upper().startswith(("INSERT", "UPDATE", "DELETE", "BEGIN"))
        for sql in statements
    )
    c.close()


def test_no_due_birthdays_requires_zero_calculations_and_unknown_stays_visible(
    tmp_path,
):
    from swimresults.athletes.profiles.ages.service import refresh_club_ages
    from swimresults.athletes.service import fetch_swimmer_summaries

    _, c = _age_database(tmp_path)
    c.execute(
        "INSERT INTO swimmers(swimmer_id,name,gender,roster_page,roster_url,swimmer_url,last_seen_at) VALUES(2,'Unknown','F',0,'','','now')"
    )
    c.execute(
        "INSERT INTO team_roster_members(team_roster_id,swimmer_id,added_at,added_by,updated_at,updated_by) VALUES(2,2,'now','test','now','test')"
    )
    c.commit()
    club = c.execute("SELECT club_id FROM current_club").fetchone()[0]
    with patch.object(
        CurrentAge, "calculate", side_effect=AssertionError("no birthdays due")
    ):
        assert (
            refresh_club_ages(c, club, instant=datetime(2026, 1, 16, 5, tzinfo=UTC))
            == 0
        )
    assert {
        r["swimmer_id"] for r in fetch_swimmer_summaries(c, season_key="29:short")
    } == {1, 2}
    assert {
        r["swimmer_id"]
        for r in fetch_swimmer_summaries(c, season_key="29:short", age_group="11")
    } == {1}
    c.close()


def test_intentional_recalculation_is_audited_and_separate_from_birthdays(tmp_path):
    from swimresults.athletes.profiles.ages.service import recalculate_season_assignments
    import json

    _, c = _age_database(tmp_path)
    before = c.execute("SELECT assignment_json FROM season_age_assignments").fetchone()[
        0
    ]
    c.execute(
        "UPDATE swimmer_identity_profiles SET birth_date='2014-01-17' WHERE swimmer_id=1"
    )
    recalculate_season_assignments(
        c, 1, roster_id=2, actor="reviewer", reason="Verified corrected birth record"
    )
    after = c.execute("SELECT assignment_json FROM season_age_assignments").fetchone()[
        0
    ]
    assert before != after
    audit = json.loads(
        c.execute(
            "SELECT metadata_json FROM audit_logs WHERE action='ages.assignment_recalculated'"
        ).fetchone()[0]
    )
    assert audit["before"] == json.loads(before) and audit["after"] == json.loads(after)
    assert (
        c.execute("SELECT eligibility_age FROM team_roster_members").fetchone()[0] == 9
    )
    c.close()


def test_cutoff_days_and_year_rollover_use_canonical_boundaries():
    for day, expected in ((6, ("10",)), (7, ("10",)), (8, ("9 & under",))):
        assert (
            SeasonAgeAssignment.resolve(
                CourseSeason(29, "short"), f"2016-03-{day:02}", 9
            ).groups
            == expected
        )
    value = CurrentAge.calculate("2010-01-01", 7, date(2026, 12, 31))
    assert value.age == 16 and value.next_refresh_on == date(2027, 1, 1)
    assert CurrentAge.calculate("2010-01-01", 7, date(2027, 1, 1)).age == 17


def test_managed_worker_catches_up_before_yield_and_stops(tmp_path):
    from flask import Flask
    from swimresults.athletes.profiles.ages.runtime import birthday_processing
    import sqlite3
    import threading

    path, c = _age_database(tmp_path)
    c.close()
    app = Flask(__name__)
    app.config["RESULTS_DB_PATH"] = path
    with birthday_processing(path, app=app):
        with sqlite3.connect(path) as c:
            assert (
                c.execute("SELECT age_calculated_on FROM club_athletes").fetchone()[0]
                >= "2026-01-17"
            )
            assert (
                c.execute("SELECT completed_on FROM club_age_refresh_state").fetchone()[
                    0
                ]
                >= "2026-01-17"
            )
        assert any(
            thread.name == "birthday-age-refresh" for thread in threading.enumerate()
        )
    assert not any(
        thread.name == "birthday-age-refresh" for thread in threading.enumerate()
    )


def test_age_query_is_private_scoped_and_contains_no_history_or_dob(tmp_path):
    from swimresults.athletes.queries import roster_ages
    from types import SimpleNamespace
    from werkzeug.datastructures import MultiDict

    _, c = _age_database(tmp_path)
    arguments = MultiDict({"roster_key": "29:short"})
    with patch("swimresults.shared.ages.age_day", return_value=date(2026, 1, 16)):
        data = roster_ages(c, arguments, SimpleNamespace(gender="M", age_group="11"))
    assert [row["swimmer_id"] for row in data["swimmers"]] == [1]
    assert data["age_day"] == "2026-01-16" and data["age_fresh"]
    assert set(data["swimmers"][0]) == {
        "swimmer_id",
        "swimmer_age",
        "age_source",
        "age_calculated_on",
        "age_fresh",
    }
    assert (
        roster_ages(c, arguments, SimpleNamespace(gender="F", age_group="11"))[
            "swimmers"
        ]
        == []
    )
    assert (
        roster_ages(c, arguments, SimpleNamespace(gender="M", age_group="10"))[
            "swimmers"
        ]
        == []
    )
    c.close()


@pytest.mark.parametrize("producer", ("hy3", "roster_id", "roster_name"))
def test_equal_imported_age_is_retained_as_evidence_without_changing_assignment(
    tmp_path,
    producer,
):
    from types import SimpleNamespace
    from swimresults.imports.repository import upsert_swimmer_profile

    _, c = _age_database(tmp_path)
    c.execute("UPDATE swimmers SET usaswimming_id='BIRTHDAY123' WHERE swimmer_id=1")
    if producer == "roster_name":
        c.execute(
            "UPDATE swimmers SET name='Birthday Example',usaswimming_id=NULL WHERE swimmer_id=1"
        )
    saved = c.execute("SELECT assignment_json FROM season_age_assignments").fetchone()[
        0
    ]
    imported = SimpleNamespace(
        usaswimming_id="BIRTHDAY123",
        first_name="Birthday",
        last_name="Example",
        preferred_name="",
        gender="M",
        age=10,
    )
    with patch(
        "swimresults.platform.age_functions.age_day", return_value=date(2026, 1, 16)
    ):
        if producer == "hy3":
            assert upsert_swimmer_profile(c, imported, imported_at="2026-01-16") == 1
        else:
            from swimresults.athletes.profiles.importer import import_roster_profiles
            from swimresults.athletes.rosters.file import RosterMember

            member = RosterMember(
                age=10,
                birthday="2015-01-17",
                gender="M",
                id_card_number="BIRTHDAY123",
                first_name="Birthday",
                last_name="Example",
                roster="Swimmer",
                full_name="Birthday Example",
                is_swimmer=True,
                source_row=2,
            )
            import_roster_profiles(
                c, [member], imported_at="2026-01-16", source_label="test"
            )
        assert tuple(
            c.execute("SELECT swimmer_age,imported_age FROM swimmers").fetchone()
        ) == (10, 10)
        c.execute(
            "UPDATE swimmer_identity_profiles SET birth_date='invalid' WHERE swimmer_id=1"
        )
    assert tuple(
        c.execute(
            "SELECT swimmer_age,age_source,next_age_refresh_on FROM swimmers"
        ).fetchone()
    ) == (10, "imported_age", None)
    assert (
        c.execute("SELECT assignment_json FROM season_age_assignments").fetchone()[0]
        == saved
    )
    c.close()


@pytest.mark.parametrize("second_age", (12, 14))
def test_birthdate_corrections_move_swimmers_to_the_correct_export_tab(
    tmp_path, second_age
):
    from swimresults.results.exports.service import (
        normalize_export_selection,
        build_export_sheets,
    )
    from swimresults.athletes.profiles.service import update_roster_swimmer

    _, c = _age_database(tmp_path)
    c.execute(
        "INSERT INTO swimmers(swimmer_id,name,gender,swimmer_age,roster_page,roster_url,swimmer_url,last_seen_at) VALUES (2,'Second','M',?,0,'import://2','import://2','now')",
        (second_age,),
    )
    c.execute(
        "INSERT INTO team_roster_members(team_roster_id,swimmer_id,added_at,added_by,updated_at,updated_by,eligibility_age) VALUES (2,2,'now','test','now','test',14)"
    )
    before = normalize_export_selection(c, season_id="29", course="Y")
    assert [sheet["title"] for sheet in build_export_sheets(c, selection=before)] == [
        "Boys 11", f"Boys {second_age}",
    ]
    c.commit()
    for swimmer_id, first_name in ((1, "Birthday"), (2, "Second")):
        assert update_roster_swimmer(
            c, swimmer_id,
            {"first_name": first_name, "last_name": "Swimmer", "gender": "M",
             "birth_date": "2011-01-01", "usaswimming_id": f"SWIMMER{swimmer_id}"},
            timestamp="2026-12-05", actor="coach",
        )
    selection = normalize_export_selection(c, season_id="29", course="Y")
    assert set(selection.group.swimmer_ids) == {1, 2}
    sheets = build_export_sheets(c, selection=selection)
    assert [sheet["title"] for sheet in sheets] == ["Boys 15"]
    assert {row["name"] for row in sheets[0]["athletes"]} == {"Birthday Swimmer", "Second Swimmer"}
    with pytest.raises(ValueError, match="No results are available"):
        normalize_export_selection(
            c, season_id="29", course="Y",
            coach_scope={"allowed_gender": "M", "allowed_age_group": "11"},
        )
    restricted = normalize_export_selection(
        c,
        season_id="29",
        course="Y",
        coach_scope={"allowed_gender": "M", "allowed_age_group": "15-16"},
    )
    assert set(restricted.group.swimmer_ids) == {1, 2}
    assert {
        row["name"]
        for row in build_export_sheets(c, selection=restricted)[0]["athletes"]
    } == {"Birthday Swimmer", "Second Swimmer"}
    c.close()


def test_startup_crossing_boundary_catches_up_before_ready(tmp_path):
    from flask import Flask
    from swimresults.athletes.profiles.ages.runtime import birthday_processing
    import sqlite3

    path, c = _age_database(tmp_path)
    c.close()
    before = datetime(2026, 1, 17, 4, 59, 59, tzinfo=UTC)
    after = datetime(2026, 1, 17, 5, 0, 1, tzinfo=UTC)

    class BoundaryClock(datetime):
        calls = 0

        @classmethod
        def now(cls, tz=None):
            cls.calls += 1
            return before if cls.calls == 1 else after

    app = Flask(__name__)
    with (
        patch("swimresults.athletes.profiles.ages.runtime.datetime", BoundaryClock),
        patch("swimresults.shared.ages.datetime", BoundaryClock),
    ):
        with birthday_processing(path, app=app):
            with sqlite3.connect(path) as c:
                assert (
                    c.execute(
                        "SELECT completed_on FROM club_age_refresh_state"
                    ).fetchone()[0]
                    == "2026-01-17"
                )
                assert c.execute(
                    "SELECT swimmer_age,next_age_refresh_on FROM club_athletes"
                ).fetchone() == (11, "2027-01-17")


def test_archive_restore_retains_original_saved_assignment(tmp_path):
    from swimresults.athletes.rosters.service import (
        archive_swimmer,
        restore_archived_swimmer,
    )

    _, c = _age_database(tmp_path)
    before = tuple(c.execute("SELECT * FROM season_age_assignments").fetchone())
    assert archive_swimmer(
        c, 1, actor="test", current_season_id=29, current_course_type="short"
    )
    assert tuple(c.execute("SELECT * FROM season_age_assignments").fetchone()) == before
    c.execute(
        "UPDATE swimmer_identity_profiles SET birth_date='2010-01-01' WHERE swimmer_id=1"
    )
    c.commit()
    with (
        patch(
            "swimresults.athletes.rosters.service.current_season_id", return_value=29
        ),
        patch(
            "swimresults.athletes.rosters.service.current_course_type",
            return_value="short",
        ),
    ):
        assert restore_archived_swimmer(c, 1, actor="test")
    assert tuple(c.execute("SELECT * FROM season_age_assignments").fetchone()) == before
    assert (
        c.execute(
            "SELECT swimmer_id FROM team_roster_members WHERE team_roster_id=2"
        ).fetchone()[0]
        == 1
    )
    c.close()


def test_worker_retries_failed_transaction_and_records_diagnostic(tmp_path):
    from flask import Flask
    import sqlite3
    from swimresults.athletes.profiles.ages import runtime
    from swimresults.athletes.profiles.ages.service import refresh_due_ages

    path, c = _age_database(tmp_path)
    c.execute(
        "CREATE TRIGGER fail_age_marker BEFORE UPDATE ON club_age_refresh_state BEGIN SELECT RAISE(ABORT,'retry birthday'); END"
    )
    c.commit()
    c.close()
    attempts = []

    def retry_after_rollback(*args, **kwargs):
        try:
            attempts.append(1)
            return refresh_due_ages(*args, **kwargs)
        except sqlite3.IntegrityError:
            with sqlite3.connect(path) as failed:
                assert (
                    failed.execute("SELECT swimmer_age FROM club_athletes").fetchone()[
                        0
                    ]
                    == 10
                )
                failed.execute("DROP TRIGGER fail_age_marker")
            raise

    app = Flask(__name__)
    app.config["RESULTS_DB_PATH"] = path
    with patch.object(runtime, "refresh_due_ages", side_effect=retry_after_rollback):
        with runtime.birthday_processing(path, app=app):
            with sqlite3.connect(path) as ready:
                assert (
                    ready.execute("SELECT swimmer_age FROM club_athletes").fetchone()[0]
                    == 11
                )
                assert ready.execute(
                    "SELECT action,exception_type FROM audit_logs WHERE action='ages.refresh_failed'"
                ).fetchone() == ("ages.refresh_failed", "IntegrityError")
    assert len(attempts) == 2


def test_offline_age_migration_failure_rolls_back_schema_and_facts(tmp_path):
    import sqlite3
    from tests._test_data import restore_pre_standards_cache_schema
    from swimresults.platform.migrations import run_migrations
    from swimresults.shared.paths import MIGRATIONS_DIR

    _, c = _age_database(tmp_path)
    restore_pre_standards_cache_schema(c)
    assert run_migrations(c, MIGRATIONS_DIR, through_version=40) == 1
    schema = [
        tuple(row)
        for row in c.execute(
            "SELECT type,name,sql FROM sqlite_master ORDER BY type,name"
        )
    ]
    athletes = [tuple(row) for row in c.execute("SELECT * FROM club_athletes")]
    members = [tuple(row) for row in c.execute("SELECT * FROM roster_members")]
    with patch.object(
        SeasonAgeAssignment, "resolve", side_effect=ValueError("invalid assignment")
    ):
        with pytest.raises(sqlite3.OperationalError, match="user-defined function"):
            run_migrations(c, MIGRATIONS_DIR, through_version=41)
    assert [
        tuple(row)
        for row in c.execute(
            "SELECT type,name,sql FROM sqlite_master ORDER BY type,name"
        )
    ] == schema
    assert [tuple(row) for row in c.execute("SELECT * FROM club_athletes")] == athletes
    assert [tuple(row) for row in c.execute("SELECT * FROM roster_members")] == members
    assert run_migrations(c, MIGRATIONS_DIR, through_version=41) == 1
    assert c.execute("SELECT count(*) FROM roster_age_assignments").fetchone()[0] == 1
    assert not c.execute("PRAGMA foreign_key_check").fetchall()
    c.close()


@pytest.mark.parametrize("producer", ("profile_edit", "season_edit", "season_create"))
def test_dob_profile_writes_never_invent_imported_age_evidence(tmp_path, producer):
    from swimresults.athletes.profiles.service import update_roster_swimmer
    from swimresults.athletes.profiles.repository import save_season_identity_profile

    _, c = _age_database(tmp_path)
    values = {
        "first_name": "Birthday",
        "last_name": "Example",
        "preferred_name": "",
        "gender": "M",
        "birth_date": "2014-01-17",
        "usaswimming_id": "BIRTHDAY123",
        "display_name": "Birthday Example",
        "swimmer_age": 11,
    }
    with (
        patch("swimresults.platform.age_functions.age_day", return_value=date(2026, 1, 17)),
        patch("swimresults.athletes.profiles.service.age_day", return_value=date(2026, 1, 17)),
    ):
        if producer == "profile_edit":
            assert update_roster_swimmer(c, 1, values, timestamp="2026-01-17", actor="coach")
            swimmer_id = 1
        else:
            swimmer_id = save_season_identity_profile(
                c,
                values,
                swimmer_id=None if producer == "season_create" else 1,
                timestamp="2026-01-17",
            )
        assert tuple(c.execute(
            "SELECT swimmer_age,imported_age,age_source FROM swimmers WHERE swimmer_id=?",
            (swimmer_id,),
        ).fetchone()) == (12, None, "dob")
    c.close()
