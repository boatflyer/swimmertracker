from contextlib import closing
import sqlite3

import pytest

from swimresults.platform.database import connect_results_db
from swimresults.athletes.rosters.service import remove_current_roster_swimmers
from swimresults.shared.commands import CommandError
from tests.test_cleanup_workflows import populated
from tests._query_helpers import response_data


@pytest.mark.parametrize(
    "gender,age,single",
    [("F", "", False), ("", "15-16", False), ("F", "", True), ("", "15-16", True)],
)
def test_restricted_removal_rejects_every_out_of_scope_member(
    populated, gender, age, single
):
    fixture, _, client = populated
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        db.execute(
            "UPDATE swimmers SET last_error=NULL, swimmer_age=10, gender='M' WHERE swimmer_id=2"
        )
        db.execute(
            "UPDATE coach_accounts SET scope_gender=?, scope_age_group=?, scope_can_manage_meets=1 WHERE email='example@example.com' AND club_slug='fmc'",
            (gender, age),
        )
        db.commit()
    fixture._configure_roster(swimmer_ids=(1, 2))
    token = fixture._csrf_token(client, "/club/fmc/roster")
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        before = [tuple(row) for row in db.execute("SELECT * FROM team_roster_members")]
    path = (
        "/club/fmc/roster/swimmers/2/remove"
        if single
        else "/club/fmc/roster/swimmers/remove-selected"
    )
    assert (
        client.post(
            path, data={"csrf_token": token, "swimmer_id": ["1", "2"]}
        ).status_code
        == 403
    )
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        assert [
            tuple(row) for row in db.execute("SELECT * FROM team_roster_members")
        ] == before
    assert (
        client.post(
            "/club/fmc/roster/swimmers/1/remove", data={"csrf_token": token}
        ).status_code
        == 302
    )


def test_removal_rolls_back_and_revalidates_after_another_writer(populated):
    fixture, _, _ = populated
    fixture._configure_roster(swimmer_ids=(1,))
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        before = [tuple(row) for row in db.execute("SELECT * FROM team_roster_members")]
        db.execute(
            "CREATE TRIGGER fail_removal BEFORE DELETE ON roster_members BEGIN SELECT RAISE(ABORT, 'injected failure'); END"
        )
        db.commit()
        with pytest.raises(sqlite3.IntegrityError):
            remove_current_roster_swimmers(db, {1})
        assert not db.in_transaction
        assert [
            tuple(row) for row in db.execute("SELECT * FROM team_roster_members")
        ] == before
        db.execute("DROP TRIGGER fail_removal")
        db.commit()
        with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as other:
            assert remove_current_roster_swimmers(other, {1}) == {1}
        with pytest.raises(CommandError):
            remove_current_roster_swimmers(db, {1})
        assert (
            db.execute("SELECT COUNT(*) FROM results WHERE swimmer_id=1").fetchone()[0]
            == 2
        )


def test_api_search_and_history_keep_independent_contracts(populated):
    fixture, _, client = populated
    base = "/club/fmc/api/v1/athletes"
    for search, count in [("", 1), ("lic", 1), ("nonmatching", 0), ("%", 1)]:
        assert (
            len(
                response_data(client.get(base, query_string={"search": search}))[
                    "swimmers"
                ]
            )
            == count
        )
    for search, count in [("", 2), ("free", 1), ("nonmatching", 0)]:
        response = client.get(
            base + "/1",
            query_string={"event_search": search, "include": "history,standards"},
        )
        data = response_data(response)
        assert len(data["results"]) == count
        assert data["history"]["swimmer"]["swimmer_id"] == data["swimmer"]["swimmer_id"]
        assert "birth_date" not in str(data) and "_eligibility_age" not in str(data)
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        db.execute(
            "UPDATE coach_accounts SET scope_gender='M' WHERE email='example@example.com' AND club_slug='fmc'"
        )
        db.commit()
    assert response_data(client.get(base + "?search=Alice&gender=F"))["swimmers"] == []
    assert client.get(base + "/1?include=history,standards").status_code == 404


def test_mixed_roster_removal_is_atomic(populated):
    fixture, _, _ = populated
    fixture._configure_roster(swimmer_ids=(1,))
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        before = [tuple(row) for row in db.execute("SELECT * FROM team_roster_members")]
        with pytest.raises(CommandError):
            remove_current_roster_swimmers(db, {1, 999999})
        assert not db.in_transaction
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        assert [
            tuple(row) for row in db.execute("SELECT * FROM team_roster_members")
        ] == before


def test_explicit_missing_roster_is_empty_and_historical_detail_keeps_results(
    populated,
):
    fixture, _, client = populated
    missing = response_data(client.get("/club/fmc/api/v1/athletes?roster_key=99:short"))
    assert missing["swimmers"] == []
    assert (
        client.get("/club/fmc/api/v1/athletes/1?roster_key=99:short").status_code == 404
    )
    fixture._configure_roster(swimmer_ids=())
    detail = response_data(client.get("/club/fmc/api/v1/athletes/1?roster_key=29:long"))
    assert len(detail["results"]) == 2
    assert [m["meet_id"] for m in detail["available_meets"]] == [10]


def test_saved_group_projection_preserves_counts_without_current_age_replacement(
    populated,
):
    from swimresults.athletes.service import (
        fetch_swimmer_detail,
        fetch_swimmer_summaries,
    )
    from swimresults.shared.championship_calendar import contexts_for_age_groups

    fixture, _, _ = populated
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        db.execute(
            "UPDATE team_roster_members SET eligibility_age=12 WHERE swimmer_id=1"
        )
        from swimresults.athletes.profiles.ages.service import recalculate_season_assignments
        roster_id = db.execute("SELECT team_roster_id FROM team_rosters WHERE season_id=29 AND course_type='long'").fetchone()[0]
        recalculate_season_assignments(db, 1, roster_id=roster_id, actor="test", reason="Establish the historical group from verified evidence")
        db.execute("UPDATE swimmers SET swimmer_age=40 WHERE swimmer_id=1")
        db.commit()
        statements = []
        db.set_trace_callback(statements.append)
        rows = fetch_swimmer_summaries(db, season_key="29:long", age_groups=("12",))
        assert len(rows) == 1
        assert (
            rows[0]["swimmer_age"],
            rows[0]["result_count"],
            rows[0]["event_count"],
            rows[0]["meet_count"],
        ) == (40, 2, 2, 1)
        detail = fetch_swimmer_detail(
            db, 1, roster_key="29:long", age_contexts=contexts_for_age_groups(("12",))
        )
        assert detail["swimmer"]["swimmer_age"] == 40 and detail["swimmer"]["eligibility_age"] == 12 and len(detail["results"]) == 2
        assert not any("AS roster_added_at" in sql for sql in statements)
        db.set_trace_callback(None)
        db.execute(
            "UPDATE team_roster_members SET eligibility_age=-1 WHERE swimmer_id=1"
        )
        db.commit()
        assert fetch_swimmer_summaries(db, season_key="29:long")[0]["current_groups"] == ["12"]
        assert len(fetch_swimmer_detail(db, 1, roster_key="29:long")["results"]) == 2


def test_championship_dob_scope_overrides_imported_age_for_removal(populated):
    from swimresults.shared.championship_calendar import (
        contexts_for_age_groups,
        group_metadata,
    )

    fixture, _, client = populated
    fixture._configure_roster(swimmer_ids=(1,))
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        db.execute(
            "INSERT OR REPLACE INTO swimmer_identity_profiles(swimmer_id, first_name, last_name, preferred_name, birth_date, updated_at) VALUES (1, 'Alice', 'Example', '', '2018-07-01', '2026-09-07')"
        )
        db.execute(
            "UPDATE coach_accounts SET scope_age_group='15-16' WHERE email='example@example.com' AND club_slug='fmc'"
        )
        db.commit()
    fixture._configure_roster(swimmer_ids=(1,))
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        before = db.execute(
            "SELECT COUNT(*) FROM team_roster_members WHERE swimmer_id=1"
        ).fetchone()[0]
    token = fixture._csrf_token(client, "/club/fmc/roster")
    assert (
        client.post(
            "/club/fmc/roster/swimmers/1/remove", data={"csrf_token": token}
        ).status_code
        == 403
    )
    assert (
        "15-16"
        not in group_metadata("2018-07-01", 15, contexts_for_age_groups(("15-16",)))[
            "current_groups"
        ]
    )
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as db:
        assert (
            db.execute(
                "SELECT COUNT(*) FROM team_roster_members WHERE swimmer_id=1"
            ).fetchone()[0]
            == before
        )


def test_invalid_bulk_ids_and_csrf_cannot_partially_remove_members(populated):
    fixture, _, client = populated
    fixture._configure_roster(swimmer_ids=(1,))
    token = fixture._csrf_token(client, '/club/fmc/roster')
    path = '/club/fmc/roster/swimmers/remove-selected'
    assert client.post(path, data={'swimmer_id': ['1']}).status_code == 400
    assert client.post(path, data={'csrf_token': token, 'swimmer_id': ['1', 'invalid']}).status_code == 400
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as db:
        assert remove_current_roster_swimmers(db, {1}) == {1}


def test_success_metadata_preserves_server_request_id_and_positional_status(populated):
    from flask import g
    from swimresults.api.http import success
    _, app, _ = populated
    with app.test_request_context('/club/fmc/api/v1/athletes'):
        g.api_request_id = 'server-id'
        response, status = success({'name': 'Élodie'}, 201, meta={'request_id': 'caller-id', 'effective_scope': {'gender': 'F'}})
        assert status == 201 and response.mimetype == 'application/json'
        assert response.json == {'data': {'name': 'Élodie'}, 'error': None, 'meta': {'request_id': 'server-id', 'effective_scope': {'gender': 'F'}}}


def test_current_removal_is_club_local_and_missing_roster_fails_closed(populated):
    from swimresults.athletes.rosters.repository import create_or_update_season_roster, upsert_roster_member
    from swimresults.athletes.rosters.service import current_season_defaults
    fixture, _, client = populated
    fixture._configure_roster(swimmer_ids=(1,))
    defaults = current_season_defaults()
    with closing(connect_results_db(fixture.db_path, club_slug='rise')) as db:
        db.execute("INSERT INTO swimmers(swimmer_id,name,gender,swimmer_age,roster_page,roster_url,swimmer_url,last_seen_at) VALUES (1,'Other Club Swimmer','F',15,0,'other-club','other-club','2026-09-07')")
        db.commit()
        with pytest.raises(CommandError):
            remove_current_roster_swimmers(db, {1})
        roster = create_or_update_season_roster(db, season_id=defaults['season_id'], course_type=defaults['course_type'], timestamp='2026-09-07', actor='test')
        upsert_roster_member(db, team_roster_id=roster, swimmer_id=1, eligibility_age=15, timestamp='2026-09-07', actor='test')
        db.commit()
    token = fixture._csrf_token(client, '/club/fmc/roster')
    assert client.post('/club/fmc/roster/swimmers/1/remove', data={'csrf_token': token}).status_code == 302
    with closing(connect_results_db(fixture.db_path, club_slug='rise')) as db:
        assert db.execute('SELECT COUNT(*) FROM team_roster_members WHERE swimmer_id=1').fetchone()[0] == 1
        assert db.execute('SELECT name FROM swimmers WHERE swimmer_id=1').fetchone()[0] == 'Other Club Swimmer'
