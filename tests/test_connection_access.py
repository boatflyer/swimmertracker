import sqlite3
from unittest.mock import patch

import pytest

from swimresults.api.registry import QUERY_SPECS, uses_read_only_namespace
from swimresults.platform.club_namespace import NamespaceAccessMode, SPECS
from swimresults.platform.database import connect_results_db
from swimresults.platform.request_db import get_results_db
from tests.test_cleanup_workflows import populated
from tests.test_shared_athletes import prepare_destination
from swimresults.athletes.transfers.service import transfer_athlete


def scoped_rows(connection):
    return {
        name: sorted((tuple(row) for row in connection.execute(f'SELECT * FROM "{name}"')), key=repr)
        for name in [*(spec.base_name for spec in SPECS), "current_club", "meet_display_contexts"]
    }


def test_read_mode_preserves_every_alias_and_granted_history(populated):
    fixture, app, client = populated
    values = prepare_destination(fixture)
    writer = connect_results_db(fixture.db_path, club_slug="fmc")
    transfer = transfer_athlete(writer, values, actor="test")
    writer.close()
    for club in ("fmc", "rise"):
        writer = connect_results_db(fixture.db_path, club_slug=club)
        with patch("swimresults.platform.club_namespace._generic_write_triggers", side_effect=AssertionError("constructed writes")), patch("swimresults.platform.club_namespace._results_write_triggers", side_effect=AssertionError("constructed writes")):
            reader = connect_results_db(fixture.db_path, club_slug=club, access_mode=NamespaceAccessMode.READ_ONLY)
        assert scoped_rows(reader) == scoped_rows(writer)
        assert reader.execute("SELECT count(*) FROM sqlite_temp_master WHERE type='trigger'").fetchone()[0] == 0
        assert writer.execute("SELECT count(*) FROM sqlite_temp_master WHERE type='trigger'").fetchone()[0] == 3 * len(SPECS)
        assert reader.execute("PRAGMA query_only").fetchone()[0] == 1
        if club == "rise":
            times = reader.execute("SELECT swimmer_id,time_text,source_url FROM results ORDER BY time_seconds").fetchall()
            assert [(row[0], row[1]) for row in times] == [(transfer["swimmer_id"], "52.10"), (transfer["swimmer_id"], "57.10")]
            assert all(row[2].startswith("transfer://") for row in times)
        for statement in ("DELETE FROM swimmers", "DELETE FROM main.club_athletes", "CREATE TEMP TABLE accidental (id INTEGER)"):
            with pytest.raises(sqlite3.OperationalError):
                reader.execute(statement)
        reader.close()
        writer.close()


def test_overlapping_local_ids_remain_isolated(populated):
    fixture, _, _ = populated
    writer = connect_results_db(fixture.db_path, club_slug="rise")
    writer.execute("INSERT INTO swimmers(swimmer_id,name,gender,roster_page,roster_url,swimmer_url,last_seen_at) VALUES (1,'Other club','M',0,'','','2026-10-17')")
    writer.commit()
    writer.close()
    for club, name, count in (("fmc", "Alice Example", 2), ("rise", "Other club", 0)):
        reader = connect_results_db(fixture.db_path, club_slug=club, access_mode=NamespaceAccessMode.READ_ONLY)
        assert reader.execute("SELECT name FROM swimmers WHERE swimmer_id=1").fetchone()[0] == name
        assert reader.execute("SELECT COUNT(*) FROM results WHERE swimmer_id=1").fetchone()[0] == count
        reader.close()


@pytest.mark.parametrize("change", [
    "DELETE FROM schema_version WHERE version=33",
    "INSERT INTO schema_version SELECT * FROM schema_version WHERE version=33",
    "DELETE FROM schema_version WHERE version=(SELECT MAX(version) FROM schema_version)",
    "UPDATE clubs SET retired_at='2026-10-17' WHERE slug='fmc'",
])
@pytest.mark.parametrize("mode", list(NamespaceAccessMode))
def test_connections_revalidate_live_ledger_and_club(populated, change, mode):
    fixture, _, _ = populated
    connect_results_db(fixture.db_path, club_slug="fmc", access_mode=mode).close()
    with sqlite3.connect(fixture.db_path) as writer:
        writer.execute(change)
    with pytest.raises(RuntimeError):
        connect_results_db(fixture.db_path, club_slug="fmc", access_mode=mode)


def test_release_migrations_are_not_rescanned_per_connection(populated):
    fixture, _, _ = populated
    with patch("swimresults.platform.schema.migration_files", side_effect=AssertionError("release rescan")):
        connect_results_db(fixture.db_path, club_slug="fmc").close()
        with sqlite3.connect(fixture.db_path) as writer:
            writer.execute("DELETE FROM schema_version WHERE version=33")
        with pytest.raises(RuntimeError, match="incomplete"):
            connect_results_db(fixture.db_path, club_slug="fmc")


def test_route_policy_requires_registered_reads():
    for query_type in QUERY_SPECS:
        assert uses_read_only_namespace("query", "GET", {"query_type": query_type})
        assert uses_read_only_namespace("query", "HEAD", {"query_type": query_type})
    for endpoint, method, args in (
        ("query", "POST", {"query_type": "swimmer.list"}),
        ("query", "GET", {"query_type": "unknown"}),
        ("share_access", "GET", {}),
        ("planned_meet_create", "POST", {}),
        (None, "GET", {}),
    ):
        assert not uses_read_only_namespace(endpoint, method, args)


def test_auth_and_handler_reuse_one_read_connection_and_commands_write(populated):
    fixture, app, client = populated
    opened = []
    connector = app.config["CONNECT_RESULTS_DB"]

    def record(*args, **kwargs):
        connection = connector(*args, **kwargs)
        opened.append((connection, kwargs["access_mode"]))
        return connection

    app.config["CONNECT_RESULTS_DB"] = record

    def verify_reuse(response):
        assert opened[-1][0] is get_results_db()
        return response

    app.after_request_funcs.setdefault(None, []).append(verify_reuse)
    response = client.get("/club/fmc/api/v1/athletes")
    assert response.status_code == 200
    assert "no-store" in response.headers["Cache-Control"]
    assert len(opened) == 1 and opened[0][1] is NamespaceAccessMode.READ_ONLY
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[0][0].execute("SELECT 1")
    opened.clear()
    with client.session_transaction() as session:
        csrf = session.setdefault("csrf_token", "connection-test-csrf")
    response = client.post("/club/fmc/api/v1/meets", json={
        "name": "Writable route", "start_date": "2026-10-20", "course": "Y", "status": "draft",
    }, headers={"X-CSRF-Token": csrf, "Idempotency-Key": "read-mode-command"})
    assert response.status_code == 201
    assert len(opened) == 1 and opened[0][1] is NamespaceAccessMode.READ_WRITE
    meet_id = response.json["data"]["id"]
    opened.clear()
    response = client.get(f"/club/fmc/api/v1/meets/{meet_id}")
    assert response.status_code == 200
    assert response.json["data"]["name"] == "Writable route"
    assert len(opened) == 1 and opened[0][1] is NamespaceAccessMode.READ_ONLY
    reader = connect_results_db(fixture.db_path, club_slug="fmc", access_mode=NamespaceAccessMode.READ_ONLY)
    assert reader.execute("SELECT name FROM planned_meets WHERE planned_meet_id=?", (meet_id,)).fetchone()[0] == "Writable route"
    reader.close()


def test_failed_setup_closes_connection_and_teardown_recovers(populated):
    fixture, app, client = populated
    real_connect = sqlite3.connect
    opened = []

    def track(*args, **kwargs):
        connection = real_connect(*args, **kwargs)
        opened.append(connection)
        return connection

    with sqlite3.connect(fixture.db_path) as writer:
        writer.execute("DELETE FROM schema_version WHERE version=33")
    with patch("swimresults.platform.database.sqlite3.connect", side_effect=track):
        with pytest.raises(RuntimeError, match="incomplete"):
            connect_results_db(fixture.db_path, club_slug="fmc", access_mode=NamespaceAccessMode.READ_ONLY)
    assert len(opened) == 1
    with pytest.raises(sqlite3.ProgrammingError, match="closed"):
        opened[0].execute("SELECT 1")
    assert client.get("/club/fmc/api/v1/athletes").status_code == 500
    with sqlite3.connect(fixture.db_path) as writer:
        writer.execute("INSERT INTO schema_version VALUES (33,'test')")
    assert client.get("/club/fmc/api/v1/athletes").status_code == 200


def test_query_rejects_changed_account_revision_on_next_request(populated):
    fixture, _, client = populated
    assert client.get("/club/fmc/api/v1/athletes").status_code == 200
    with client.session_transaction() as session:
        account_id = session["coach_account_id"]
    with sqlite3.connect(fixture.db_path) as writer:
        writer.execute("UPDATE coach_accounts SET auth_revision=auth_revision+1 WHERE coach_account_id=?", (account_id,))
    assert client.get("/club/fmc/api/v1/athletes").status_code == 401
    with client.session_transaction() as session:
        assert "auth_role" not in session


def test_mistaken_query_write_fails_without_writable_retry(populated):
    fixture, app, client = populated
    opened = []
    connector = app.config["CONNECT_RESULTS_DB"]

    def record(*args, **kwargs):
        opened.append(kwargs["access_mode"])
        return connector(*args, **kwargs)

    def accidental_write(connection, arguments, access):
        connection.execute("DELETE FROM main.club_athletes")

    app.config["CONNECT_RESULTS_DB"] = record
    with patch.dict("swimresults.api.query_service.HANDLERS", {"swimmer.list": accidental_write}):
        assert client.get("/club/fmc/api/v1/athletes").status_code == 500
    assert opened == [NamespaceAccessMode.READ_ONLY]
    response = client.get("/club/fmc/api/v1/athletes")
    assert response.status_code == 200
    assert [row["swimmer_id"] for row in response.json["data"]["swimmers"]] == [1]
