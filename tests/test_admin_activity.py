from contextlib import closing
from datetime import UTC, datetime
from io import BytesIO
import json
from zipfile import ZipFile

from bs4 import BeautifulSoup
from openpyxl import load_workbook
from werkzeug.security import generate_password_hash

from swimresults.admin.audit.repository import insert_audit_log
from swimresults.platform.database import connect_results_db
from tests._test_auth_helpers import insert_coach_account
from tests.test_cleanup_workflows import populated
from tests.test_submission_api import headers


def owner_client(fixture, app):
    email, password = "activity-owner@example.test", "OwnerPassword123!"
    insert_coach_account(
        fixture.db_path, email=email, password_hash=generate_password_hash(password),
        role="owner",
    )
    client = app.test_client()
    csrf = fixture._csrf_token(client, "/admin/login")
    assert client.post("/admin/login", data={"email": email, "password": password, "csrf_token": csrf}).status_code == 302
    return client


def test_request_logs_flag_probes_and_rate_limits_without_exposing_raw_paths(populated, caplog):
    fixture, app, coach = populated
    anonymous = app.test_client()
    ip = {"REMOTE_ADDR": "198.51.100.72"}
    probe = anonymous.get("/config/.ENV.local?test-private-value", environ_overrides=ip)
    assert probe.status_code == 404
    for _ in range(11):
        limited = anonymous.post("/login", data={}, environ_overrides=ip)
    assert limited.status_code == 429
    assert f"request id={probe.headers['X-Request-ID']} method=GET path=<unmatched> status=404" in caplog.text
    assert "security.env_probe ip=198.51.100.72" in caplog.text
    assert "security.rate_limited ip=198.51.100.72" in caplog.text
    assert "test-private-value" not in caplog.text and ".ENV.local" not in caplog.text
    with closing(connect_results_db(fixture.db_path)) as connection:
        rows = connection.execute(
            "SELECT action, ip_address, status_code, path FROM audit_logs WHERE category='request_security' ORDER BY audit_log_id"
        ).fetchall()
    assert [tuple(row) for row in rows] == [
        ("security.env_probe", "198.51.100.72", 404, None),
        ("security.rate_limited", "198.51.100.72", 429, "/login"),
    ]
    assert coach.get("/admin/?section=activity").status_code == 302
    owner = owner_client(fixture, app)
    diagnostics = BeautifulSoup(owner.get("/admin/diagnostics").data, "html.parser")
    flagged = next(row for row in diagnostics.select("tr") if row.select_one("td code") and row.select_one("td code").text == "198.51.100.72")
    assert [cell.text for cell in flagged.select("td")][:3] == ["198.51.100.72", "1", "1"]
    assert b"security.env_probe" not in owner.get("/admin/?section=activity").data


def test_spreadsheet_downloads_audit_generation_and_preserve_exact_data(populated):
    fixture, app, client = populated
    fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
    csrf = fixture._csrf_token(client, "/club/fmc/team-results/group-sheet")
    base = "/club/fmc/spreadsheet/export/results/"
    params = {"season_id": "29", "course": "Y", "gender": "F", "age_group": "15-16", "csrf_token": csrf}
    csv = client.post(base + "csv", data=params)
    assert csv.status_code == 200 and b"52.10" in csv.data
    grouped = {**params, "export_group": "F|15-16"}
    csv_zip = client.post(base + "csv", data=grouped)
    assert csv_zip.status_code == 200
    with ZipFile(BytesIO(csv_zip.data)) as archive:
        assert any(b"52.10" in archive.read(name) for name in archive.namelist())
    xlsx = client.post(base + "xlsx", data=grouped)
    assert xlsx.status_code == 200
    workbook = load_workbook(BytesIO(xlsx.data), read_only=True)
    assert any(cell == "52.10" for sheet in workbook for row in sheet.values for cell in row)
    assert client.post(base + "xlsx", data={**grouped, "csrf_token": "invalid"}).status_code == 400

    created = client.post("/club/fmc/api/v1/meets", headers=headers(client),
                          json={"name": "Audit export meet", "start_date": "2026-03-18", "course": "Y"})
    assert created.status_code == 201
    meet_id = created.json["data"]["id"]
    entries = client.post(f"/club/fmc/spreadsheet/export/meet/{meet_id}/csv", data={"csrf_token": csrf})
    assert entries.status_code == 200 and b"Audit export meet" in entries.data
    with closing(connect_results_db(fixture.db_path)) as connection:
        rows = connection.execute(
            "SELECT action, club_slug, actor_email, status_code, metadata_json FROM audit_logs WHERE category='data_export' ORDER BY audit_log_id"
        ).fetchall()
    assert [tuple(row)[:4] for row in rows] == [
        ("spreadsheet.results_exported", "fmc", "example@example.com", 200),
    ] * 3 + [("spreadsheet.meet_entries_exported", "fmc", "example@example.com", 200)]
    metadata = [json.loads(row["metadata_json"]) for row in rows]
    assert [item["format"] for item in metadata] == ["csv", "csv-zip", "xlsx", "csv"]
    assert [item["outcome"] for item in metadata] == ["Generated"] * 4
    assert metadata[-1]["planned_meet_id"] == meet_id
    owner = owner_client(fixture, app)
    activity = owner.get("/admin/?section=activity&club=fmc&actor=example%40example.com&action=spreadsheet.results_exported")
    assert activity.status_code == 200
    assert len(BeautifulSoup(activity.data, "html.parser").select("[data-audit-entry]")) == 3


def test_audit_write_failure_does_not_undo_committed_action(populated, caplog):
    fixture, _, client = populated
    with closing(connect_results_db(fixture.db_path)) as connection:
        connection.execute("""
            CREATE TRIGGER fail_audit_insert BEFORE INSERT ON audit_logs
            WHEN NEW.action='meet.created' BEGIN SELECT RAISE(ABORT, 'test audit failure'); END
        """)
    key = headers(client)
    payload = {"name": "Committed with audit unavailable", "start_date": "2026-03-18", "course": "Y"}
    path = "/club/fmc/api/v1/meets"
    created = client.post(path, headers=key, json=payload)
    assert created.status_code == 201
    assert client.post(path, headers=key, json=payload).json["data"] == created.json["data"]
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as connection:
        row = connection.execute("SELECT name, start_date, course FROM planned_meets WHERE planned_meet_id=?", (created.json["data"]["id"],)).fetchone()
        assert tuple(row) == (payload["name"], payload["start_date"], payload["course"])
        assert connection.execute("SELECT 1 FROM audit_logs WHERE action='meet.created'").fetchone() is None
    assert caplog.text.count("audit_log_failed action=meet.created") == 1


def test_activity_cursor_reaches_all_retained_actions(populated):
    fixture, app, _ = populated
    now = datetime.now(UTC)
    with closing(connect_results_db(fixture.db_path)) as connection, connection:
        for index in range(215):
            insert_audit_log(connection, {
                "occurred_at": now.isoformat(), "level": "info", "category": "results",
                "action": "test.change", "description": f"Change {index}", "club_slug": "fmc",
                "actor_type": "coach", "actor_email": "test@example.test", "metadata_json": "{}",
            })
    client = owner_client(fixture, app)
    path = f"/admin/?section=activity&club=fmc&action=test.change&actor=test%40example.test&date_through={now.date()}"
    seen = []
    totals = []
    while path:
        response = client.get(path)
        assert response.status_code == 200
        document = BeautifulSoup(response.data, "html.parser")
        rows = document.select("[data-audit-entry]")
        seen.extend(row.select("td")[1].contents[0] for row in rows)
        totals.append(len(rows))
        next_page = document.select_one("[data-audit-next]")
        path = next_page["href"] if next_page else None
    assert totals == [50, 50, 50, 50, 15]
    assert seen == [f"Change {index}" for index in reversed(range(215))]
