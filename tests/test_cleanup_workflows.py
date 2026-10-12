from pathlib import Path
import json
import sqlite3

import pytest

from swimresults.runtime.factory import create_app
from swimresults.imports.models import ParsedMeet, ParsedResult
from swimresults.imports.normalization import build_meet_id
from swimresults.imports.repository import write_meet_results
from swimresults.imports.application import confirm_import
from swimresults.imports.commands import ReviewDecision
from swimresults.platform.club_namespace import install_club_namespace
from swimresults.platform.database import connect_results_db
from swimresults.platform.transactions import transaction
from swimresults.meets.repository import create_planned_meet, link_imported_meet
from swimresults.meets.service import delete_planned_meet, validate_meet_form
from swimresults.api.registry import QUERY_SPECS, API_PATHS
from swimresults.api.query_service import HANDLERS
from tests import test_webapp as fixtures


@pytest.fixture
def populated():
    fixture = fixtures.WebAppTests(methodName="runTest")
    fixture.setUp()
    app = create_app(fixture.db_path)
    app.config["TESTING"] = True
    client = app.test_client()
    fixture._coach_login(client)
    yield fixture, app, client
    fixture.tearDown()


def source_file(fixture, filename="atomic.hy3", name="Atomic Invite", seconds=61.25):
    path = fixture.db_path.parent / "hy3_uploads" / "fmc" / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join([fixtures.build_b1_line(name=name), *fixtures.build_result_swimmer_lines(
        team_code="FMC", member_number="99101", last_name="Created", first_name="Atomic",
        usaswimming_id="ATOMIC123456789", time_seconds=seconds)]), encoding="latin-1")
    return path


def counts(connection):
    return {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("swimmers", "swimmer_identity_profiles", "swimmer_identity_aliases", "results", "swimmer_meets",
                          "team_roster_members", "planned_meets", "planned_meet_result_links", "import_result_evidence", "identity_evidence")}


def test_failed_file_rolls_back_identity_meet_results_and_evidence(populated):
    fixture, app, client = populated
    path = source_file(fixture)
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    before = counts(connection)
    connection.execute("CREATE TRIGGER injected_failure BEFORE INSERT ON result_sources BEGIN SELECT RAISE(ABORT, 'test interruption'); END")
    connection.commit()
    with pytest.raises(sqlite3.IntegrityError):
        confirm_import(connection, path, team_codes={"FMC"}, decision=ReviewDecision(create_meet=True), actor="test")
    assert counts(connection) == before
    failed = connection.execute("SELECT status, planned_meet_id FROM import_runs ORDER BY import_run_id DESC LIMIT 1").fetchone()
    assert tuple(failed) == ("failed", None)
    connection.execute("DROP TRIGGER injected_failure")
    connection.commit()
    run_id, _ = confirm_import(connection, path, team_codes={"FMC"}, decision=ReviewDecision(create_meet=True), actor="test")
    assert counts(connection)["results"] > before["results"]
    connection.close()
    assert client.get(f"/club/fmc/api/v1/meet-results/runs/{run_id}").get_json()["data"]["status"] == "completed"


def test_completed_review_and_summary_survive_source_removal(populated):
    fixture, app, client = populated
    path = source_file(fixture)
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    run_id, _ = confirm_import(connection, path, team_codes={"FMC"}, decision=ReviewDecision(create_meet=True), actor="test")
    snapshot = json.loads(connection.execute("SELECT review_json FROM import_runs WHERE import_run_id = ?", (run_id,)).fetchone()[0])
    assert snapshot["result_count"] == 1
    assert snapshot["recognized_count"] == 1
    connection.close()
    path.unlink()
    review = client.get(f"/club/fmc/upload/review/{path.name}")
    assert review.status_code == 200
    assert b"Atomic Invite" in review.data and b"Atomic" in review.data
    assert b"fieldset disabled" in review.data
    assert b"import-complete" not in review.data
    assert b"Review decisions again" not in review.data
    assert b"Update decisions" not in review.data
    assert b"Saved import details." not in review.data
    summary = client.get(f"/club/fmc/upload/?completed={run_id}")
    assert summary.status_code == 200
    assert b"results were added" in summary.data
    assert client.get(f"/club/rise/upload/review/{path.name}").status_code in {401, 403}
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    with transaction(connection):
        connection.execute("UPDATE import_runs SET review_json='{}' WHERE import_run_id=?", (run_id,))
    connection.close()
    legacy = client.get(f"/club/fmc/upload/review/{path.name}")
    assert legacy.status_code == 200
    assert b"1 results saved at import time" in legacy.data
    assert b"Detailed decisions were not saved" in legacy.data
    assert b"import-upload-form" not in legacy.data
    assert b"import-history" not in legacy.data


def test_plain_request_aliases_do_not_acquire_writer_or_create_main_schema(populated):
    fixture, app, client = populated
    writer = sqlite3.connect(fixture.db_path)
    writer.execute("BEGIN IMMEDIATE")
    connection = sqlite3.connect(fixture.db_path)
    statements = []
    connection.set_trace_callback(statements.append)
    install_club_namespace(connection, "fmc", include_results_tables=True, include_hy3_tables=True)
    assert connection.execute("SELECT COUNT(*) FROM results").fetchone()[0] > 0
    assert not any("BEGIN IMMEDIATE" in statement or "CREATE TABLE" in statement or "CREATE INDEX" in statement for statement in statements)
    assert not connection.in_transaction
    connection.close()
    writer.rollback()
    writer.close()


def test_deletion_preserves_other_source_then_removes_all_derived_times(populated):
    fixture, app, client = populated
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    before = counts(connection)
    meet = ParsedMeet("Shared Invite", "Pool", "2026-03-14", "2026-03-14", "Y")
    result = ParsedResult(member_number="12345", team_code="FMC", distance=100, stroke_letter="A", course="Y", round_letter="F", time_seconds=50.25, swimmer_age=15)
    planned_ids = []
    with transaction(connection):
        for index, source in enumerate(("/uploads/shared.hy3", "/uploads/shared.mdb")):
            planned_id = create_planned_meet(connection, validate_meet_form({"name": f"Plan {index}", "start_date": meet.start_date}, timestamp="2026-09-05", actor="test"))
            planned_ids.append(planned_id)
            write_meet_results(connection, source_file=source, meet=meet, swimmer_ids_by_member={("FMC", "12345"): 1}, parsed_results=[result], source_kind="hy3" if index == 0 else "meet_manager")
            link_imported_meet(connection, planned_meet_id=planned_id, imported_meet_id=build_meet_id(meet), source_file=source, linked_at="2026-09-05", actor="test")
    assert connection.execute("SELECT COUNT(*) FROM import_result_evidence WHERE meet_id = ?", (build_meet_id(meet),)).fetchone()[0] == 2
    assert connection.execute("SELECT COUNT(*) FROM results WHERE meet_id = ?", (build_meet_id(meet),)).fetchone()[0] == 1
    delete_planned_meet(connection, planned_ids[1])
    survivor = connection.execute("SELECT source_url, time_seconds FROM results WHERE meet_id = ?", (build_meet_id(meet),)).fetchone()
    assert tuple(survivor) == ("/uploads/shared.hy3", 50.25)
    assert connection.execute("SELECT meet_name FROM swimmer_meets WHERE meet_id = ?", (build_meet_id(meet),)).fetchone()[0] == "Shared Invite"
    delete_planned_meet(connection, planned_ids[0])
    assert counts(connection)["results"] == before["results"]
    assert counts(connection)["swimmers"] == before["swimmers"]
    assert counts(connection)["team_roster_members"] == before["team_roster_members"]
    assert connection.execute("SELECT COUNT(*) FROM swimmer_meets WHERE meet_id = ?", (build_meet_id(meet),)).fetchone()[0] == 0
    connection.close()
    detail = client.get("/club/fmc/api/v1/athletes/1?include=history,standards").get_json()["data"]
    assert detail["results"]
    assert all(row["meet_id"] != build_meet_id(meet) for row in detail["results"])
    assert all(row["meet_id"] != build_meet_id(meet) for row in detail["history"]["swims"])
    group = client.get("/club/fmc/api/v1/reports/group-times", query_string={"season": "29:Y", "gender": "F", "age_group": "15-16"})
    assert group.status_code == 200
    assert group.get_json()["data"]["athletes"]
    assert "Shared Invite" not in group.get_data(as_text=True)
    relay = client.get("/club/fmc/api/v1/reports/relays", query_string={"course": "Y", "gender": "F", "age_group": "15-16", "relay_type": "400_free"})
    assert relay.status_code == 200
    assert "Shared Invite" not in relay.get_data(as_text=True)
    token = fixture._csrf_token(client, "/club/fmc/spreadsheet")
    export = client.post("/club/fmc/spreadsheet/export/results/csv", data={"csrf_token": token, "season_id": "29", "course": "Y", "gender": "F", "age_group": "15-16"})
    assert export.status_code == 200
    assert b"Alice Example" in export.data
    assert b"Shared Invite" not in export.data



def test_query_envelope_validation_and_history_share_populated_rows(populated):
    fixture, app, client = populated
    response = client.get("/club/fmc/api/v1/athletes/1?include=history,standards")
    assert response.status_code == 200
    body = response.get_json()
    assert set(body) == {"error", "data", "meta"}
    assert body["error"] is None
    assert body["meta"]["effective_scope"]["club"] == "fmc"
    detail = body["data"]
    assert detail["results"] and detail["history"]["swims"]
    times = {(row["meet_id"], row["time_seconds"]) for row in detail["results"]}
    assert all((row["meet_id"], row["time_seconds"]) in times for row in detail["history"]["swims"])
    assert "birth_date" not in json.dumps(body) and "_birth_date" not in json.dumps(body)
    for invalid in ("swimmer_id=oops", "swimmer_id=1&club_id=2", "swimmer_id=1&role=owner", "swimmer_id=1&include=secrets", "swimmer_id=1&swimmer_id=2"):
        rejected = client.get("/club/fmc/api/v1/athletes/1?" + invalid)
        assert rejected.status_code == 400
        assert rejected.get_json()["error"]["code"] == "invalid_query"
    for old in ("/api/swimmers", "/club/fmc/api/swimmers", "/club/fmc/api/swimmers/1/analysis"):
        assert client.get(old).status_code == 404
    assert client.get("/club/fmc/api/query/unknown").status_code == 404
    assert client.get("/club/fmc/api/v1/athletes/999999").status_code == 404


@pytest.mark.parametrize("query_name", sorted(QUERY_SPECS))
def test_every_registered_query_requires_authentication(populated, query_name):
    fixture, app, client = populated
    import re
    path = re.sub(r'<int:[^>]+>', '1', API_PATHS[query_name])
    response = app.test_client().get(f"/club/fmc{path}")
    assert response.status_code == 401
    assert "error" in response.get_json()


def test_all_query_specs_have_registered_handlers_and_scope_contracts(populated):
    fixture, app, client = populated
    assert set(HANDLERS) == set(QUERY_SPECS)
    for spec in QUERY_SPECS.values():
        assert spec.row_scope and spec.capability and spec.maximum_rows > 0
        assert spec.cache_policy == ("private, no-cache" if spec.name == "standards.list" else "private, no-store")
    dashboard = client.get("/club/fmc/api/v1/reports/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.get_json()["data"]["counts"]


def test_linked_delete_http_csrf_and_other_club_rows_are_preserved(populated):
    fixture, app, client = populated
    path = source_file(fixture)
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    _, planned_id = confirm_import(connection, path, team_codes={"FMC"}, decision=ReviewDecision(create_meet=True), actor="test")
    meet = connection.execute("SELECT imported_meet_id FROM planned_meet_result_links WHERE planned_meet_id = ?", (planned_id,)).fetchone()[0]
    public_id = connection.execute("SELECT public_id FROM planned_meets WHERE planned_meet_id=?", (planned_id,)).fetchone()[0]
    connection.close()
    other = connect_results_db(fixture.db_path, club_slug="rise")
    other.execute("INSERT INTO swimmers (swimmer_id,name,gender,roster_page,roster_url,swimmer_url,last_seen_at) VALUES (1,'Other club athlete','F',0,'','','now')")
    other.execute("INSERT INTO results (swimmer_id,meet_id,event_id,event_name,time_text,time_seconds,source_url) VALUES (1,?,'100','Other club event','55.00',55.0,?)", (meet,str(path.resolve())))
    other.commit()
    before = counts(other)
    assert client.post(f"/club/fmc/meets/{planned_id}/delete").status_code == 400
    token = fixture._csrf_token(client, f"/club/fmc/meets/{public_id}")
    assert client.post(f"/club/fmc/meets/{planned_id}/delete", data={"csrf_token":token}).status_code == 302
    assert counts(other) == before
    other.close()
    assert client.get("/club/fmc/meets/orphan-results").status_code == 403


def test_query_refreshes_revoked_view_permission_and_hides_foreign_objects(populated):
    fixture, app, client = populated
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    connection.execute("UPDATE swimmers SET last_error = NULL, swimmer_age = 15 WHERE swimmer_id = 2")
    connection.commit()
    fixture._configure_roster(swimmer_ids=(1, 2))
    connection.execute("UPDATE coach_accounts SET scope_can_view = 0 WHERE club_slug='fmc'")
    connection.commit()
    for name in ("swimmer.list", "standards.list", "group-times.options"):
        assert client.get(f"/club/fmc{API_PATHS[name]}").status_code == 403
    connection.execute("UPDATE coach_accounts SET scope_can_view = 1, scope_gender='M' WHERE club_slug='fmc'")
    connection.commit()
    connection.close()
    response = client.get("/club/fmc/api/v1/athletes?gender=F").get_json()
    assert response["meta"]["effective_scope"]["gender"] == "M"
    assert response["data"]["swimmers"]
    assert all(row["gender"] == "M" for row in response["data"]["swimmers"])
    assert client.get("/club/fmc/api/v1/athletes/1?include=history,standards").status_code == 404
    assert client.get("/club/rise/api/v1/athletes/1?include=history,standards").status_code == 403


def test_registered_query_documentation_is_current():
    from scripts.document_queries import render
    assert Path("docs/query-api.md").read_text() == render()


def test_deleting_one_plan_preserves_a_source_linked_to_another_plan(populated):
    fixture, app, client = populated
    path = source_file(fixture)
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    run_id, first = confirm_import(connection, path, team_codes={"FMC"}, decision=ReviewDecision(create_meet=True), actor="test")
    meet_id = connection.execute("SELECT imported_meet_id FROM planned_meet_result_links WHERE planned_meet_id = ?", (first,)).fetchone()[0]
    with transaction(connection):
        second = create_planned_meet(connection, validate_meet_form({"name": "Second plan", "start_date": "2026-09-06"}, timestamp="2026-09-05", actor="test"))
        link_imported_meet(connection, planned_meet_id=second, imported_meet_id=meet_id, source_file=str(path.resolve()), linked_at="2026-09-05", actor="test")
    count = connection.execute("SELECT COUNT(*) FROM results").fetchone()[0]
    delete_planned_meet(connection, first)
    assert connection.execute("SELECT COUNT(*) FROM results").fetchone()[0] == count
    assert tuple(connection.execute("SELECT status, planned_meet_id FROM import_runs WHERE import_run_id = ?", (run_id,)).fetchone()) == ("completed", second)
    connection.close()


def test_populated_version_26_upgrade_preserves_rows_and_backfills_evidence(tmp_path):
    from tests._legacy import legacy_database
    from swimresults.platform.legacy_namespace import install_club_namespace as install_legacy
    from swimresults.platform.schema import migrate_database, LATEST_SCHEMA_VERSION
    connection = sqlite3.connect(tmp_path / 'legacy.sqlite')
    connection.row_factory = sqlite3.Row
    legacy_database(connection)
    install_legacy(connection,'fmc',include_results_tables=True,include_hy3_tables=True)
    connection.execute("INSERT INTO swimmers(swimmer_id,name,gender,roster_page,roster_url,swimmer_url,last_seen_at) VALUES (1,'Legacy Swimmer','F',0,'','','2026-01-01')")
    connection.execute("INSERT INTO swimmer_meets VALUES (1,11,'Legacy Invite','2026-03-01','','source.hy3')")
    connection.execute("INSERT INTO results(swimmer_id,meet_id,event_id,event_name,round_name,time_text,result_url,source_url) VALUES (1,11,'free100','100 Free','Finals','60.00','','source.hy3')")
    connection.commit()
    assert migrate_database(connection)==LATEST_SCHEMA_VERSION-26
    install_club_namespace(connection,'fmc',include_results_tables=True,include_hy3_tables=True)
    assert connection.execute('SELECT count(*) FROM results').fetchone()[0]==1
    assert connection.execute('SELECT count(*) FROM import_result_evidence').fetchone()[0]==1
    assert migrate_database(connection)==0
    assert not connection.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name GLOB 'club_*__*'").fetchone()
    assert not connection.execute('PRAGMA foreign_key_check').fetchall()
    connection.close()
