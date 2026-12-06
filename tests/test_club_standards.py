import json
import re
import sqlite3
from io import BytesIO
from uuid import uuid4
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

pytest_plugins = ["tests.test_cleanup_workflows"]
from swimresults.platform.database import connect_results_db
from swimresults.platform.schema import LATEST_SCHEMA_VERSION
from swimresults.results.standards.service import (
    classify_standard,
    classify_illinois_qualifiers,
    individual_event_catalog,
    list_standard_sets,
    save_standard_set,
    standard_set_detail,
    custom_standard_rows,
)
from swimresults.results.standards.loader import load_illinois_standards
from swimresults.shared.commands import CommandError


@pytest.fixture
def manager(populated):
    fixture, app, client = populated
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    connection.execute("UPDATE coach_accounts SET role='admin' WHERE club_slug='fmc'")
    connection.commit()
    connection.close()
    token = fixture._csrf_token(client, "/club/fmc/manage")
    return fixture, app, client, token


def custom_payload(age="11", gender="F", course="SCY"):
    return {
        "name": "Club goals",
        "tables": [
            {
                "age_group": age,
                "gender": gender,
                "course": course,
                "rows": [
                    {"label": "State", "times": {"50 FR": "28.50"}},
                    {"label": "Regional", "times": {"50 FR": "35.00"}},
                ],
            }
        ],
    }


def command(client, token, method, path, payload, key=None):
    return client.open(
        "/club/fmc/api/v1/standard-sets" + path,
        method=method,
        json=payload,
        headers={"X-CSRF-Token": token, "Idempotency-Key": key or uuid4().hex},
    )


def test_manage_lifecycle_revision_idempotency_and_exact_storage(manager):
    fixture, _, client, token = manager
    assert b"Your standards" in client.get("/club/fmc/manage").data
    key = uuid4().hex
    response = command(client, token, "POST", "", custom_payload(), key)
    assert response.status_code == 201
    item = response.json["data"]
    assert (
        command(client, token, "POST", "", custom_payload(), key).json["data"] == item
    )
    path = "/" + item["standard_set_id"]
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    assert (
        connection.execute(
            "SELECT COUNT(*) FROM standard_sets WHERE reference_source IS NULL"
        ).fetchone()[0]
        == 1
    )
    detail = standard_set_detail(connection, item["standard_set_id"])
    assert detail["tables"] == custom_payload()["tables"]
    assert b"Club goals" in client.get("/club/fmc/manage/standards" + path).data
    changed = custom_payload()
    changed["tables"][0]["rows"][0]["times"]["50 FR"] = "29.99"
    response = command(
        client, token, "PUT", path, {**changed, "revision": item["revision"]}
    )
    assert response.status_code == 200
    assert (
        command(
            client, token, "PUT", path, {**changed, "revision": item["revision"]}
        ).status_code
        == 409
    )
    stored = json.loads(
        connection.execute("SELECT rows_json FROM standard_tables").fetchone()[0]
    )
    assert stored[0]["times"]["50 FR"] == "29.99"
    assert (
        command(
            client,
            token,
            "DELETE",
            path,
            {"revision": response.json["data"]["revision"]},
        ).status_code
        == 200
    )
    assert connection.execute("SELECT COUNT(*) FROM standard_tables").fetchone()[0] == 0
    assert client.get("/club/fmc/manage/standards" + path).status_code == 404
    connection.close()


def test_applied_standards_are_club_age_gender_course_specific_and_refresh_immediately(
    manager,
):
    fixture, app, client, token = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    national = next(
        item
        for item in list_standard_sets(connection)
        if item["reference_source"].startswith("usa_")
    )
    catalog = individual_event_catalog("SCY")
    connection.close()
    response = command(
        client,
        token,
        "PATCH",
        "/" + national["standard_set_id"],
        {"revision": 0, "enabled": False},
    )
    assert response.status_code == 200
    assert client.get("/club/fmc/api/v1/standards").json["data"]["standards"] == []
    created = command(client, token, "POST", "", custom_payload()).json["data"]
    payload = client.get("/club/fmc/api/v1/standards").json["data"]["standards"]
    assert payload == [
        {
            "age_group": "11",
            "gender": "Female",
            "event": "50 FR",
            "course": "SCY",
            "standards": [
                {
                    "label": "State",
                    "time": "28.50",
                    "seconds": 28.5,
                    "appearance": {
                        "color": None,
                        "bold": True,
                        "italic": False,
                        "underline": False,
                    },
                },
                {
                    "label": "Regional",
                    "time": "35.00",
                    "seconds": 35.0,
                    "appearance": {
                        "color": None,
                        "bold": False,
                        "italic": True,
                        "underline": False,
                    },
                },
            ],
        }
    ]
    row = {
        "swimmer_age": 11,
        "event_course": "Y",
        "event_distance": 50,
        "event_stroke": "1",
        "time_seconds": 28.5,
    }
    with app.test_request_context("/club/fmc/"):
        from flask import request

        request.environ["swimresults.club_slug"] = "fmc"
        assert individual_event_catalog("SCY") == catalog
        assert classify_standard(row, "F")["standard_label"] == "State"
        assert (
            classify_standard({**row, "time_seconds": 28.51}, "F")["standard_label"]
            == "Regional"
        )
        assert (
            classify_standard({**row, "time_seconds": 35.01}, "F")["standard_label"]
            is None
        )
        for age in (10, 12):
            assert (
                classify_standard({**row, "swimmer_age": age}, "F")["standard_label"]
                is None
            )
        assert classify_standard(row, "M")["standard_label"] is None
        assert (
            classify_standard({**row, "event_course": "L"}, "F")["standard_label"]
            is None
        )
    toggled = command(
        client,
        token,
        "PATCH",
        "/" + created["standard_set_id"],
        {"revision": 1, "enabled": False},
    )
    assert toggled.status_code == 200
    assert client.get("/club/fmc/api/v1/standards").json["data"]["standards"] == []
    other = app.test_client()
    fixture._coach_login_custom(
        other, club_slug="rise", email="example@example.com", password="1234"
    )
    assert len(other.get("/club/rise/api/v1/standards").json["data"]["standards"]) > 0
    assert (
        other.get(
            "/club/rise/manage/standards/" + created["standard_set_id"]
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "age,inside,outside",
    [
        ("9 & under", (8, 9), (10,)),
        ("15-16", (15, 16), (14, 17)),
        (">18", (19, 20), (18,)),
    ],
)
def test_custom_age_boundaries_and_empty_reference_rows(manager, age, inside, outside):
    _, app, client, token = manager
    command(client, token, "POST", "", custom_payload(age))
    with app.test_request_context("/club/fmc/"):
        from flask import request

        request.environ["swimresults.club_slug"] = "fmc"
        from swimresults.results.standards.service import standard_candidates

        for number in inside:
            assert any(
                row["label"] == "State"
                for row in standard_candidates(number, "F", "50 FR", "SCY")
            )
        for number in outside:
            assert all(
                row["label"] != "State"
                for row in standard_candidates(number, "F", "50 FR", "SCY")
            )
        rows = custom_standard_rows([age], "F", ["50 FR", "100 FR"], "SCY")
        assert rows[0]["cells"] == {"50 FR": "28.50", "100 FR": None}


def test_candidate_reuse_preserves_exact_scope_appearance_and_same_request_edits(manager, monkeypatch):
    _, app, client, token = manager
    created = command(client, token, "POST", "", custom_payload()).json["data"]
    from swimresults.results.standards import service
    from swimresults.athletes.history import _national_standards_for
    from swimresults.platform.request_db import get_results_db
    from flask import request

    matches = []
    original = service.age_matches_group

    def count_matches(age, group):
        matches.append((age, group))
        return original(age, group)

    monkeypatch.setattr(service, "age_matches_group", count_matches)
    with app.test_request_context("/club/fmc/"):
        request.environ["swimresults.club_slug"] = "fmc"
        candidates = service.standard_candidates(11, "F", "50 FR", "SCY")
        count = len(matches)
        assert count > 0
        result = {"swimmer_age": 11, "event_distance": 50, "event_stroke": "1",
                  "event_course": "Y", "time_seconds": 28.5}
        classification = service.classify_standard(result, "F")
        history = _national_standards_for(11, "F", "50 FR", "SCY")
        assert len(matches) == count
        state = next(row for row in candidates if row["label"] == "State")
        assert state["seconds"] == 28.5
        expected_appearance = state["appearance"].copy()
        state["seconds"] = 1
        state["appearance"]["bold"] = not expected_appearance["bold"]
        candidates.clear()
        assert service.classify_standard(result, "F") == classification
        assert _national_standards_for(11, "F", "50 FR", "SCY") == history
        for age, gender, event, course in [(12, "F", "50 FR", "SCY"), (11, "M", "50 FR", "SCY"),
                                           (11, "F", "100 FR", "SCY"), (11, "F", "50 FR", "SCM")]:
            assert all(row["label"] != "State" for row in service.standard_candidates(age, gender, event, course))
        updated = custom_payload()
        updated["tables"][0]["rows"][0]["times"]["50 FR"] = "27.00"
        service.save_standard_set(get_results_db(), {**updated, "revision": created["revision"]},
                                  standard_set_id=created["standard_set_id"])
        refreshed = next(row for row in service.standard_candidates(11, "F", "50 FR", "SCY")
                         if row["label"] == "State")
        assert refreshed["seconds"] == 27
        assert refreshed["appearance"] == expected_appearance
    with app.test_request_context("/club/fmc/"):
        request.environ["swimresults.club_slug"] = "fmc"
        assert next(row["seconds"] for row in service.standard_candidates(11, "F", "50 FR", "SCY")
                    if row["label"] == "State") == 27


def test_dimension_lookup_matches_complete_reference_and_custom_tables(manager):
    _, app, client, token = manager
    command(client, token, "POST", "", custom_payload())
    from flask import request
    from swimresults.results.standards.loader import load_national_standards

    with app.test_request_context("/club/fmc/"):
        request.environ["swimresults.club_slug"] = "fmc"
        complete = load_national_standards()
        for gender in ("Male", "Female", None):
            for course in ("SCY", "SCM", "LCM"):
                for event in ("50 FR", "100 FL", "Unknown"):
                    subset = load_national_standards(gender=gender, event=event, course=course)
                    assert subset == {key: rows for key, rows in complete.items()
                                      if key[1:] == (gender, event, course)}


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p["tables"][0].update(age_group="18-20"),
        lambda p: p["tables"][0].update(gender="All"),
        lambda p: p["tables"][0].update(course="Y"),
        lambda p: p["tables"][0]["rows"][0]["times"].update({"50 FR": "0.00"}),
        lambda p: p["tables"][0]["rows"][0]["times"].update({"50 FR": "1:99.00"}),
        lambda p: p["tables"][0]["rows"][0]["times"].update({"50 FR": "NaN"}),
        lambda p: p["tables"][0]["rows"][0]["times"].update({"200 MED-R": "1:00.00"}),
        lambda p: p["tables"][0]["rows"].append(p["tables"][0]["rows"][0]),
        lambda p: p.update(tables=[]),
    ],
)
def test_invalid_tables_roll_back_without_a_partial_standard(manager, change):
    fixture, app, client, token = manager
    payload = custom_payload()
    change(payload)
    assert command(client, token, "POST", "", payload).status_code == 400
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    assert connection.execute("SELECT COUNT(*) FROM standard_sets").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM standard_tables").fetchone()[0] == 0
    connection.close()


def test_reference_view_delete_restore_and_illinois_application(manager):
    fixture, app, client, token = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    regional = next(
        item
        for item in list_standard_sets(connection)
        if item["reference_source"].startswith("illinois_age_group:")
    )
    detail = standard_set_detail(connection, regional["standard_set_id"])
    assert detail["tables"] and detail["tables"][0]["rows"]
    path = "/" + regional["standard_set_id"]
    assert client.get("/club/fmc/manage/standards" + path).status_code == 200
    assert (
        command(
            client, token, "PUT", path, {**custom_payload(), "revision": 0}
        ).status_code
        == 403
    )
    removed = command(client, token, "DELETE", path, {"revision": 0})
    assert removed.status_code == 200
    with app.test_request_context("/club/fmc/"):
        from flask import request

        request.environ["swimresults.club_slug"] = "fmc"
        assert not classify_illinois_qualifiers(
            {
                "swimmer_age": 11,
                "event_course": "Y",
                "event_distance": 50,
                "event_stroke": "1",
                "time_seconds": 20,
            },
            "F",
        )["regional_qualified"]
    assert all(
        item["standard_set_id"] != regional["standard_set_id"]
        for item in list_standard_sets(connection)
    )
    restored = command(client, token, "PATCH", path, {"revision": 1, "enabled": True})
    assert restored.status_code == 200
    assert not restored.json["data"]["removed"]
    with app.test_request_context("/club/fmc/"):
        from flask import request

        request.environ["swimresults.club_slug"] = "fmc"
        assert classify_illinois_qualifiers(
            {
                "swimmer_age": 11,
                "event_course": "Y",
                "event_distance": 50,
                "event_stroke": "1",
                "time_seconds": 20,
            },
            "F",
        )["regional_qualified"]
    connection.close()


def test_regional_and_age_group_qualification_keep_separate_cut_boundaries(manager):
    _, app, _, _ = manager
    with app.test_request_context("/club/fmc/"):
        from flask import request

        request.environ["swimresults.club_slug"] = "fmc"
        lookup = load_illinois_standards()
        regional = lookup[("11", "Female", "50 FR", "SCY", "regional")]
        championship = lookup[("11", "Female", "50 FR", "SCY", "age_group_champs")]
        assert championship["seconds"] < regional["seconds"]
        with pytest.raises(TypeError):
            regional["appearance"]["color"] = "#123456"
        row = {
            "swimmer_age": 11,
            "event_course": "Y",
            "event_distance": 50,
            "event_stroke": "1",
        }
        for seconds, expected in [
            (regional["seconds"] + 0.01, (False, False)),
            (regional["seconds"], (True, False)),
            (championship["seconds"] + 0.01, (True, False)),
            (championship["seconds"], (True, True)),
            (championship["seconds"] - 0.01, (True, True)),
        ]:
            result = classify_illinois_qualifiers({**row, "time_seconds": seconds}, "F")
            assert (
                result["regional_qualified"],
                result["age_group_qualified"],
            ) == expected
            assert result["regional_cut"] == regional["time"]
            assert result["age_group_cut"] == championship["time"]


def test_standards_migration_preserves_existing_facts_and_enforces_ownership(manager):
    fixture, _, _, _ = manager
    from swimresults.platform.database import configure_sqlite_runtime
    from swimresults.platform.schema import assert_schema_current, migrate_database
    from swimresults.platform.migrations import read_schema_version

    connection = sqlite3.connect(fixture.db_path)
    connection.row_factory = sqlite3.Row
    configure_sqlite_runtime(connection)
    from tests._test_data import restore_pre_settings_schema
    restore_pre_settings_schema(connection)
    connection.executescript(
        "DROP TABLE club_standard_tables; DROP TABLE club_standard_sets; "
        "DROP INDEX club_meet_public_id; DROP TRIGGER assign_meet_public_id; DROP TRIGGER immutable_meet_public_id; "
        "ALTER TABLE club_meets DROP COLUMN public_id; DELETE FROM schema_version WHERE version>=35;"
    )
    tables = (
        "time_standards",
        "result_facts",
        "result_sources",
        "clubs",
        "rosters",
        "roster_members",
    )
    old_columns = {name: ",".join(row[1] for row in connection.execute(f"PRAGMA table_info({name})")) for name in ("time_standards", "result_facts", "result_sources", "clubs", "rosters", "roster_members")}
    before = {
        name: [tuple(row) for row in connection.execute(f"SELECT * FROM {name}")]
        for name in tables
    }
    with pytest.raises(RuntimeError, match="swimresults-migrate"):
        assert_schema_current(connection)
    assert migrate_database(connection) == LATEST_SCHEMA_VERSION - 34
    assert read_schema_version(connection) == LATEST_SCHEMA_VERSION
    for name in tables:
        assert [
            tuple(row) for row in connection.execute(f"SELECT {old_columns[name]} FROM {name}")
        ] == before[name]
    club_ids = {
        row["slug"]: row["club_id"]
        for row in connection.execute("SELECT club_id,slug FROM clubs")
    }
    connection.execute(
        "INSERT INTO club_standard_sets(club_id,standard_set_id,name) VALUES(?, 'owned', 'Owned')",
        (club_ids["fmc"],),
    )
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO club_standard_tables(club_id,standard_set_id,age_group,gender,course,rows_json) VALUES(?, 'owned','11','F','SCY','[]')",
            (club_ids["rise"],),
        )
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    connection.rollback()
    connection.close()


def test_coaches_families_csrf_and_bare_urls_fail_closed(populated):
    fixture, app, coach = populated
    token = fixture._csrf_token(coach, "/club/fmc/")
    assert command(coach, token, "POST", "", custom_payload()).status_code == 403
    assert coach.get("/club/fmc/manage/standards/new").status_code == 403
    assert coach.post("/api/v1/standard-sets", json=custom_payload()).status_code == 404
    link_token = fixture._csrf_token(coach, "/club/fmc/share-links")
    share = coach.post(
        "/club/fmc/share-links",
        data={
            "csrf_token": link_token,
            "label": "Standards family",
            "share_scope": "results_page",
            "expires_option": "never",
        },
        follow_redirects=True,
    )
    share_path = re.search(
        r"/club/fmc/share/access/[A-Za-z0-9_-]+", share.data.decode()
    ).group(0)
    family = app.test_client()
    assert family.get(share_path).status_code == 302
    assert family.get("/club/fmc/api/v1/standards").status_code == 200
    family_token = fixture._csrf_token(family, "/club/fmc/team-results/swimmers")
    assert (
        command(family, family_token, "POST", "", custom_payload()).status_code == 403
    )
    assert family.get("/club/fmc/manage/standards/new").status_code == 403


def test_manager_commands_require_csrf(manager):
    _, _, client, _ = manager
    assert command(client, "wrong", "POST", "", custom_payload()).status_code == 403


@pytest.mark.parametrize(
    "appearance",
    [
        {"color": "red"},
        {"color": "#fff"},
        {"color": "#123456;background:red"},
        {"color": 123},
        {"bold": 1},
        {"italic": "true"},
        {"underline": None},
        {"font": "script"},
        [],
    ],
)
def test_invalid_achievement_styles_are_atomic(manager, appearance):
    fixture, _, client, token = manager
    payload = custom_payload()
    payload["tables"][0]["rows"][1]["appearance"] = appearance
    response = command(client, token, "POST", "", payload)
    assert response.status_code == 400
    assert response.json["error"]["code"] == "invalid_appearance"
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    assert connection.execute("SELECT count(*) FROM standard_sets").fetchone()[0] == 0
    assert connection.execute("SELECT count(*) FROM standard_tables").fetchone()[0] == 0
    connection.close()


def test_custom_events_extend_group_columns_only_when_applied(manager):
    fixture, _, client, token = manager
    fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
    payload = custom_payload("15-16")
    payload["tables"][0]["rows"] = [{"label": "State", "times": {"100 IM": "1:05.00"}}]
    created = command(client, token, "POST", "", payload).json["data"]
    url = "/club/fmc/api/v1/reports/group-times?season_id=29&course=Y&gender=F&age_group=15-16"
    group = client.get(url).json["data"]
    assert "100 IM" in group["columns"]
    assert any(
        row["cells"].get("100 IM") == "1:05.00" for row in group["standard_rows"]
    )
    response = command(
        client,
        token,
        "PATCH",
        "/" + created["standard_set_id"],
        {"revision": created["revision"], "enabled": False},
    )
    assert response.status_code == 200
    assert "100 IM" not in client.get(url).json["data"]["columns"]


def test_individual_group_analysis_and_downloads_share_applied_tables(manager):
    fixture, _, client, token = manager
    fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
    payload = custom_payload("15-16")
    appearance = {"color": "#177e89", "bold": True, "italic": True, "underline": True}
    payload["tables"][0]["rows"] = [
        {"label": "Club State", "times": {"100 FR": "53.00"}, "appearance": appearance}
    ]
    created = command(client, token, "POST", "", payload).json["data"]
    detail = client.get(
        "/club/fmc/api/v1/athletes/1?include=history,standards&course=Y&event_name=100%20Y%20Free"
    ).json["data"]
    free = next(row for row in detail["results"] if row["event_name"] == "100 Y Free")
    assert free["time_seconds"] == 52.1
    assert free["standard_label"] == "Club State"
    assert free["standard_appearance"] == appearance
    assert free["standards_basis"]["club_versions"][0]["standard_set_id"] == created["standard_set_id"]
    assert free["current_comparison"]["standard_label"] == "Club State"
    assert free["current_comparison"]["standard_appearance"] == appearance
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    assert (
        json.loads(
            connection.execute("SELECT rows_json FROM standard_tables").fetchone()[0]
        )[0]["appearance"]
        == appearance
    )
    connection.close()
    assert {
        "label": "Club State",
        "seconds": 53.0,
        "time": "53.00",
        "appearance": appearance,
    } in detail["history"]["national_standards"]
    group = client.get(
        "/club/fmc/api/v1/reports/group-times?season_id=29&course=Y&gender=F&age_group=15-16"
    ).json["data"]
    assert any(
        row["cells"]["100 FR"] == "53.00"
        and row["label"].startswith("Club State")
        and row["appearance"] == appearance
        for row in group["standard_rows"]
    )
    alice = next(row for row in group["athletes"] if row["swimmer_id"] == 1)
    assert any(
        meet["cells"].get("100 FR", {}).get("standard_label") == "Club State"
        and meet["cells"]["100 FR"]["standard_appearance"] == appearance
        and meet["cells"]["100 FR"]["standard_seconds"] == 53.0
        for meet in alice["meets"]
    )
    form = {
        "csrf_token": token,
        "season_id": "29",
        "course": "Y",
        "export_group": "F|15-16",
    }
    csv_response = client.post("/club/fmc/spreadsheet/export/results/csv", data=form)
    assert csv_response.status_code == 200
    with ZipFile(BytesIO(csv_response.data)) as archive:
        downloaded = "\n".join(
            archive.read(name).decode("utf-8-sig") for name in archive.namelist()
        )
    assert (
        "Club State · Club goals · 15-16" in downloaded
        and "53.00" in downloaded
        and "52.10" in downloaded
    )
    workbook_response = client.post(
        "/club/fmc/spreadsheet/export/results/xlsx", data=form
    )
    assert workbook_response.status_code == 200
    workbook = load_workbook(BytesIO(workbook_response.data))
    values = [
        str(cell.value or "") for sheet in workbook for row in sheet for cell in row
    ]
    assert "Club State · Club goals · 15-16" in values and "53.00" in values
    for value in ("Club State · Club goals · 15-16", "53.00"):
        styled = [
            cell
            for sheet in workbook
            for row in sheet
            for cell in row
            if str(cell.value) == value and cell.fill.fgColor.rgb == "00177e89"
        ]
        assert styled, value
        assert all(
            cell.font.bold
            and cell.font.italic
            and cell.font.underline == "single"
            and cell.font.color.rgb == "00FFFDFA"
            for cell in styled
        )
    historic_cells = [cell for sheet in workbook for row in sheet for cell in row if str(cell.value) == "52.10"]
    assert historic_cells
    assert all(cell.fill.fgColor.rgb == "00177e89" for cell in historic_cells)
    assert (
        command(
            client,
            token,
            "PATCH",
            "/" + created["standard_set_id"],
            {"revision": 1, "enabled": False},
        ).status_code
        == 200
    )
    disabled = client.get("/club/fmc/api/v1/athletes/1?include=history,standards").json[
        "data"
    ]
    assert all(row["standard_label"] != "Club State" for row in disabled["results"])
    assert all(
        row["label"] != "Club State"
        for row in disabled["history"]["national_standards"]
    )


def test_stale_invalid_table_cannot_classify_or_change_another_club(manager):
    fixture, app, client, token = manager
    created = command(client, token, "POST", "", custom_payload()).json["data"]
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    connection.execute("UPDATE standard_tables SET age_group='invalid'")
    connection.commit()
    connection.close()
    assert all(
        row["age_group"] != "invalid"
        for row in client.get("/club/fmc/api/v1/standards").json["data"]["standards"]
    )
    connection = connect_results_db(fixture.db_path, club_slug="rise")
    with pytest.raises(CommandError, match="Standard not found"):
        save_standard_set(
            connection,
            {"revision": 1, "enabled": False},
            standard_set_id=created["standard_set_id"],
            action="apply",
        )
    assert connection.execute("SELECT COUNT(*) FROM standard_sets").fetchone()[0] == 0
    connection.close()


def test_standards_revalidate_stored_tables_without_a_revision_change(manager):
    from flask import request

    fixture, app, client, token = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    national = next(
        item for item in list_standard_sets(connection)
        if item["reference_source"] and item["reference_source"].startswith("usa_")
    )
    connection.close()
    assert command(
        client, token, "PATCH", "/" + national["standard_set_id"],
        {"revision": 0, "enabled": False},
    ).status_code == 200
    created = command(client, token, "POST", "", custom_payload()).json["data"]
    row = {
        "swimmer_age": 11,
        "event_course": "Y",
        "event_distance": 50,
        "event_stroke": "1",
        "time_seconds": 28.50,
    }

    def resolved():
        with app.test_request_context("/club/fmc/"):
            request.environ["swimresults.club_slug"] = "fmc"
            return classify_standard(row, "F")

    initial = resolved()
    assert initial["standard_label"] == "State"
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    revised = custom_payload()["tables"][0]["rows"]
    revised[0]["times"]["50 FR"] = "27.00"
    connection.execute(
        "UPDATE standard_tables SET rows_json=? WHERE standard_set_id=?",
        (json.dumps(revised), created["standard_set_id"]),
    )
    connection.commit()
    changed = resolved()
    assert changed["standard_label"] == "Regional"
    assert connection.execute(
        "SELECT revision FROM standard_sets WHERE standard_set_id=?",
        (created["standard_set_id"],),
    ).fetchone()[0] == 1
    connection.execute(
        "UPDATE standard_tables SET age_group='invalid' WHERE standard_set_id=?",
        (created["standard_set_id"],),
    )
    connection.commit()
    assert resolved()["standard_label"] is None
    connection.close()


def test_reference_collections_use_opaque_ids_and_merge_illinois_levels(manager):
    fixture, _, client, _ = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    references = list_standard_sets(connection)
    assert all(
        re.fullmatch(r"[a-f0-9]{32}", item["standard_set_id"]) for item in references
    )
    youth = [
        item
        for item in references
        if item["reference_source"].startswith("illinois_age_group:")
    ]
    assert len(youth) == 1
    assert len(youth[0]["sources"]) == 2
    detail = standard_set_detail(connection, youth[0]["standard_set_id"])
    female_11 = next(
        tab
        for tab in detail["tables"]
        if (tab["age_group"], tab["gender"], tab["course"]) == ("11", "F", "SCY")
    )
    assert {row["meet_level"] for row in female_11["rows"]} == {
        "regional",
        "age_group_champs",
    }
    assert detail["tables"][0]["age_group"] == "9 & under"
    assert (
        client.get(
            "/club/fmc/manage/standards/" + youth[0]["standard_set_id"]
        ).status_code
        == 200
    )
    connection.close()


@pytest.mark.parametrize("source_index", [0, 1, 2, 3])
def test_copy_reference_preserves_all_cuts_scope_and_qualifications(
    manager, source_index
):
    fixture, _, client, token = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    references = list_standard_sets(connection)
    assert len(references) == 4
    original = standard_set_detail(
        connection, references[source_index]["standard_set_id"]
    )
    shared = [
        tuple(row)
        for row in connection.execute(
            "SELECT * FROM main.time_standards ORDER BY standard_id"
        )
    ]
    payload = {
        "name": "My reference copy",
        "copy_from": original["standard_set_id"],
        "copy_revision": original["revision"],
        "tables": original["tables"],
    }
    created = command(client, token, "POST", "", payload)
    assert created.status_code == 201, created.json
    copied = standard_set_detail(connection, created.json["data"]["standard_set_id"])
    assert copied["tables"] == original["tables"]
    assert copied["replaces_standard_set_id"] == original["standard_set_id"]
    assert standard_set_detail(connection, original["standard_set_id"])["enabled"]
    assert copied["applies_from_season"] == original["applies_from_season"]
    assert copied["applies_through_season"] == original["applies_through_season"]
    assert [
        tuple(row)
        for row in connection.execute(
            "SELECT * FROM main.time_standards ORDER BY standard_id"
        )
    ] == shared
    reapply = command(
        client,
        token,
        "PATCH",
        "/" + original["standard_set_id"],
        {"revision": original["revision"], "enabled": True},
    )
    assert reapply.status_code == 200
    assert standard_set_detail(connection, original["standard_set_id"])["enabled"]
    assert standard_set_detail(connection, copied["standard_set_id"])["enabled"]
    connection.close()


def test_no_color_keeps_aa_fill_with_custom_state_label_and_formats(manager):
    fixture, app, client, token = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    original = next(
        item
        for item in list_standard_sets(connection)
        if item["reference_source"].startswith("usa_")
    )
    original = standard_set_detail(connection, original["standard_set_id"])
    tab = next(
        tab
        for tab in original["tables"]
        if (tab["age_group"], tab["gender"], tab["course"]) == ("15-16", "F", "SCY")
    )
    for row in tab["rows"]:
        if row["label"] in {"AAA", "AAAA"}:
            row["times"]["100 FR"] = "40.00" if row["label"] == "AAA" else "39.00"
        if row["label"] == "AA":
            row["times"]["100 FR"] = "55.00"
    appearance = {"color": None, "bold": True, "italic": True, "underline": True}
    tab["rows"].append(
        {"label": "State", "times": {"100 FR": "53.00"}, "appearance": appearance}
    )
    copied = command(
        client,
        token,
        "POST",
        "",
        {
            "name": "No color State",
            "copy_from": original["standard_set_id"],
            "copy_revision": 0,
            "tables": original["tables"],
        },
    )
    assert copied.status_code == 201
    stored = standard_set_detail(connection, copied.json["data"]["standard_set_id"])
    stored_tab = next(
        tab
        for tab in stored["tables"]
        if (tab["age_group"], tab["gender"], tab["course"]) == ("15-16", "F", "SCY")
    )
    assert (
        next(row for row in stored_tab["rows"] if row["label"] == "State")["appearance"]
        == appearance
    )
    with app.test_request_context("/club/fmc/"):
        from flask import request

        request.environ["swimresults.club_slug"] = "fmc"
        result = {
            "swimmer_age": 15,
            "event_distance": 100,
            "event_stroke": "1",
            "event_course": "Y",
            "time_seconds": 52.10,
        }
        classified = classify_standard(result, "F")
        assert classified["standard_label"] == "State"
        assert classified["standard_class"] == "standard-aa"
        assert classified["standard_appearance"] == {**appearance, "color": "#cfe2f3"}
        state_reference = next(
            row
            for row in custom_standard_rows(["15-16"], "F", ["100 FR"], "SCY")
            if row["label"].startswith("State ·")
        )
        assert state_reference["style"] == "standard-none"
        assert state_reference["appearance"] == appearance
        from swimresults.results.exports.service import _apply_data_cell_style
        from openpyxl import Workbook

        cell = Workbook().active.cell(1, 1, "52.10")
        _apply_data_cell_style(cell, classified)
        assert cell.fill.fgColor.rgb == "00cfe2f3"
        assert (cell.font.bold, cell.font.italic, cell.font.underline) == (
            True,
            True,
            "single",
        )
    connection.close()


def test_copy_source_revision_and_club_boundary_fail_atomically(manager):
    fixture, _, client, token = manager
    created = command(client, token, "POST", "", custom_payload()).json["data"]
    source_id = created["standard_set_id"]
    command(client, token, "PUT", "/" + source_id, {**custom_payload(), "revision": 1})
    stale = command(
        client,
        token,
        "POST",
        "",
        {**custom_payload(), "copy_from": source_id, "copy_revision": 1},
    )
    assert stale.status_code == 409
    other = connect_results_db(fixture.db_path, club_slug="rise")
    other_source = save_standard_set(other, custom_payload())
    other.close()
    missing = command(
        client,
        token,
        "POST",
        "",
        {
            **custom_payload(),
            "copy_from": other_source["standard_set_id"],
            "copy_revision": 1,
        },
    )
    assert missing.status_code == 404
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    assert connection.execute("SELECT COUNT(*) FROM standard_sets").fetchone()[0] == 1
    assert standard_set_detail(connection, source_id)["enabled"]
    connection.close()


@pytest.mark.parametrize(
    "other_preference,enabled,removed", [(None, 1, 0), ((0, 1), 0, 1), ((1, 0), 1, 0)]
)
def test_grouped_reference_migration_preserves_preferences_and_shared_facts(
    manager, other_preference, enabled, removed
):
    fixture, _, _, _ = manager
    from swimresults.platform.schema import migrate_database
    from swimresults.shared.public_ids import stable_public_id

    scoped = connect_results_db(fixture.db_path, club_slug="fmc")
    youth = next(
        item
        for item in list_standard_sets(scoped)
        if item["reference_source"].startswith("illinois_age_group:")
    )
    sources = youth["sources"]
    club_id = scoped.execute("SELECT club_id FROM current_club").fetchone()[0]
    scoped.close()
    connection = sqlite3.connect(fixture.db_path)
    connection.row_factory = sqlite3.Row
    from tests._test_data import restore_pre_settings_schema
    restore_pre_settings_schema(connection)
    connection.executescript(
        "DROP INDEX club_meet_public_id; DROP TRIGGER assign_meet_public_id; DROP TRIGGER immutable_meet_public_id; ALTER TABLE club_meets DROP COLUMN public_id; ALTER TABLE club_standard_sets DROP COLUMN replaces_standard_set_id; DELETE FROM schema_version WHERE version>=36;"
    )
    connection.execute(
        "INSERT INTO club_standard_sets(club_id,standard_set_id,name,reference_source,enabled,removed,revision) VALUES(?,?,?,?,0,1,3)",
        (club_id, sources[0], "Old Illinois", sources[0]),
    )
    if other_preference:
        connection.execute(
            "INSERT INTO club_standard_sets(club_id,standard_set_id,name,reference_source,enabled,removed,revision) VALUES(?,?,?,?,?,?,2)",
            (club_id, sources[1], "Other Illinois", sources[1], *other_preference),
        )
    connection.commit()
    old_columns = {name: ",".join(row[1] for row in connection.execute(f"PRAGMA table_info({name})")) for name in ("time_standards", "result_facts", "result_sources", "clubs", "rosters", "roster_members")}
    before = {
        name: [tuple(row) for row in connection.execute(f"SELECT * FROM {name}")]
        for name in ("time_standards", "result_facts", "result_sources", "clubs")
    }
    assert migrate_database(connection) == LATEST_SCHEMA_VERSION - 35
    preference = connection.execute(
        "SELECT * FROM club_standard_sets WHERE club_id=?", (club_id,)
    ).fetchone()
    assert (preference["enabled"], preference["removed"], preference["revision"]) == (
        enabled,
        removed,
        4,
    )
    assert preference["standard_set_id"] == stable_public_id(
        "standard", youth["reference_source"]
    )
    assert preference["reference_source"] == youth["reference_source"]
    for name, rows in before.items():
        assert [
            tuple(row) for row in connection.execute(f"SELECT {old_columns[name]} FROM {name}")
        ] == rows
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert migrate_database(connection) == 0
    connection.close()


def test_illinois_copy_edits_both_qualification_levels_and_preserves_no_color(manager):
    fixture, app, client, token = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    youth = next(
        item
        for item in list_standard_sets(connection)
        if item["reference_source"].startswith("illinois_age_group:")
    )
    detail = standard_set_detail(connection, youth["standard_set_id"])
    original = json.loads(json.dumps(detail["tables"]))
    tab = next(
        tab
        for tab in detail["tables"]
        if (tab["age_group"], tab["gender"], tab["course"]) == ("11", "F", "SCY")
    )
    for row in tab["rows"]:
        row["times"]["50 FR"] = (
            "28.50" if row["meet_level"] == "age_group_champs" else "35.00"
        )
        row["appearance"] = {
            "color": None,
            "bold": row["meet_level"] == "age_group_champs",
            "italic": row["meet_level"] == "regional",
            "underline": True,
        }
    created = command(
        client,
        token,
        "POST",
        "",
        {
            "name": "Club Illinois cuts",
            "copy_from": youth["standard_set_id"],
            "copy_revision": 0,
            "tables": detail["tables"],
        },
    )
    assert created.status_code == 201
    assert (
        standard_set_detail(connection, youth["standard_set_id"])["tables"] == original
    )
    with app.test_request_context("/club/fmc/"):
        from flask import request

        request.environ["swimresults.club_slug"] = "fmc"
        row = {
            "swimmer_age": 11,
            "event_distance": 50,
            "event_stroke": "1",
            "event_course": "Y",
            "time_seconds": 30.00,
        }
        regional = classify_illinois_qualifiers(row, "F")
        assert (
            regional["regional_cut"],
            regional["age_group_cut"],
            regional["regional_qualified"],
            regional["age_group_qualified"],
        ) == ("35.00", "28.50", True, False)
        assert regional["regional_appearance"] == {
            "color": None,
            "bold": False,
            "italic": True,
            "underline": True,
        }
        state = classify_illinois_qualifiers({**row, "time_seconds": 28.50}, "F")
        assert (state["regional_qualified"], state["age_group_qualified"]) == (
            True,
            True,
        )
        assert state["age_group_appearance"] == {
            "color": None,
            "bold": True,
            "italic": False,
            "underline": True,
        }
        from swimresults.results.standards.service import spreadsheet_cut_rows

        cuts = spreadsheet_cut_rows(11, "F", ["50 FR"], course="SCY")
        assert {cut["meet_level"]: cut["cells"]["50 FR"] for cut in cuts} == {
            "regional": "35.00",
            "age_group_champs": "28.50",
        }
        assert all(cut["appearance"]["color"] is None for cut in cuts)
        assert custom_standard_rows(["11"], "F", ["50 FR"], "SCY") == []
    connection.close()


@pytest.mark.parametrize("source_index", range(4))
def test_reference_copy_preserves_canonical_appearance_everywhere(
    manager, source_index
):
    from flask import request
    from swimresults.results.standards.loader import load_national_standards
    from swimresults.results.standards.service import spreadsheet_cell_payload

    fixture, app, client, token = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    reference = [
        item for item in list_standard_sets(connection) if item["reference_source"]
    ][source_index]
    detail = standard_set_detail(connection, reference["standard_set_id"])

    def presentation():
        with app.test_request_context("/club/fmc/"):
            request.environ["swimresults.club_slug"] = "fmc"
            national = {
                key: [(row["label"], row["seconds"], row["appearance"]) for row in rows]
                for key, rows in load_national_standards().items()
                if not key[2].endswith("-R")
            }
            qualifiers = {
                key: (row["seconds"], row["appearance"])
                for key, row in load_illinois_standards().items()
            }
            cells = [
                spreadsheet_cell_payload(
                    {
                        "swimmer_age": age,
                        "event_course": course,
                        "event_distance": 100,
                        "event_stroke": "1",
                        "time_seconds": 20,
                        "time_text": "20.00",
                    },
                    gender,
                )
                for age in (9, 11, 15)
                for gender in ("M", "F")
                for course in ("Y", "S", "L")
            ]
            return (
                national,
                qualifiers,
                [cell.get("standard_appearance") for cell in cells],
            )

    before = presentation()
    assert all(
        "appearance" in row for table in detail["tables"] for row in table["rows"]
    )
    created = command(
        client,
        token,
        "POST",
        "",
        {
            "name": "Unchanged copy",
            "copy_from": reference["standard_set_id"],
            "copy_revision": reference["revision"],
            "tables": detail["tables"],
        },
    )
    assert created.status_code == 201
    after = presentation()
    for index in (0, 1):
        differences = [
            (key, before[index].get(key), after[index].get(key))
            for key in before[index].keys() | after[index].keys()
            if before[index].get(key) != after[index].get(key)
        ]
        assert not differences, differences[:2]
    assert after[2] == before[2]
    palette = client.get("/club/fmc/api/v1/standards").json["data"]["standards"]
    assert all("appearance" in cut for row in palette for cut in row["standards"])
    connection.close()


def test_colorless_club_achievement_inherits_reference_color(manager):
    _, app, client, token = manager
    payload = custom_payload(age="15-16")
    payload["tables"][0]["rows"] = [
        {
            "label": "Club State",
            "times": {"100 FR": "20.00"},
            "appearance": {
                "color": None,
                "bold": True,
                "italic": True,
                "underline": True,
            },
        }
    ]
    assert command(client, token, "POST", "", payload).status_code == 201
    with app.test_request_context("/club/fmc/"):
        from flask import request

        request.environ["swimresults.club_slug"] = "fmc"
        result = classify_standard(
            {
                "swimmer_age": 15,
                "event_course": "Y",
                "event_distance": 100,
                "event_stroke": "1",
                "time_seconds": 19.00,
            },
            "F",
        )
    assert result["standard_label"] == "Club State"
    assert result["standard_class"] == "standard-aaaa"
    assert result["standard_appearance"] == {
        "color": "#cccccc",
        "bold": True,
        "italic": True,
        "underline": True,
    }


@pytest.mark.parametrize("version", [34, 36])
def test_offline_reference_refresh_applies_during_upgrade_and_preserves_club_data(manager, tmp_path, version):
    from swimresults.platform.database import configure_sqlite_runtime
    from swimresults.platform.schema import migrate_database
    from swimresults.shared.paths import DEFAULT_STANDARDS_DB_PATH

    fixture, _, _, _ = manager
    scoped = connect_results_db(fixture.db_path, club_slug="fmc")
    if version == 36:
        save_standard_set(scoped, custom_payload())
    scoped.close()
    connection = sqlite3.connect(fixture.db_path)
    connection.row_factory = sqlite3.Row
    configure_sqlite_runtime(connection)
    from tests._test_data import restore_pre_settings_schema
    restore_pre_settings_schema(connection)
    if version == 34:
        connection.executescript(
            "DROP TABLE club_standard_tables; DROP TABLE club_standard_sets; "
            "DROP INDEX club_meet_public_id; DROP TRIGGER assign_meet_public_id; DROP TRIGGER immutable_meet_public_id; "
            "ALTER TABLE club_meets DROP COLUMN public_id; DELETE FROM schema_version WHERE version>=35;"
        )
    if version == 36:
        connection.executescript("DROP TABLE club_branding; DROP TABLE club_invitations; DELETE FROM schema_version WHERE version > 36;")
    tables = ["result_facts", "result_sources", "clubs", "rosters", "roster_members"]
    if version == 36:
        tables += ["club_standard_sets", "club_standard_tables"]
    old_columns = {table: ",".join(row[1] for row in connection.execute(f"PRAGMA table_info({table})")) for table in tables}
    before = {table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")] for table in tables}
    reference = tmp_path / "new-reference.sqlite"
    with sqlite3.connect(DEFAULT_STANDARDS_DB_PATH) as seed, sqlite3.connect(reference) as target:
        seed.backup(target)
        target.execute("UPDATE time_standards SET source='new-season',source_season='2027-2028' WHERE family='illinois'")
        target.commit()
    assert migrate_database(connection, standards_path=reference) == LATEST_SCHEMA_VERSION - version
    for table in tables:
        assert [tuple(row) for row in connection.execute(f"SELECT {old_columns[table]} FROM {table}")] == before[table]
    assert not connection.execute("SELECT 1 FROM club_standard_sets WHERE applies_from_season IS NOT NULL OR applies_through_season IS NOT NULL").fetchall()
    with sqlite3.connect(reference) as seed:
        expected = [tuple(row) for row in seed.execute("SELECT family,source,source_season,event,seconds FROM time_standards ORDER BY standard_id")]
    assert [tuple(row) for row in connection.execute("SELECT family,source,source_season,event,seconds FROM time_standards ORDER BY standard_id")] == expected
    empty = tmp_path / "empty-reference.sqlite"
    from swimresults.results.standards.repository import create_schema
    with sqlite3.connect(empty) as seed:
        create_schema(seed)
    with pytest.raises(ValueError, match="empty"):
        migrate_database(connection, standards_path=empty)
    assert [tuple(row) for row in connection.execute("SELECT family,source,source_season,event,seconds FROM time_standards ORDER BY standard_id")] == expected
    connection.close()


def test_motivational_defaults_presets_and_new_club_rows_match_requested_palette(manager):
    from swimresults.shared.standard_tables import AchievementAppearance
    from swimresults.shared.color_palette import workspace_color_palette

    fixture, app, client, token = manager
    expected = {
        "B": "#f4cccc", "BB": "#fff2cc", "A": "#d9ead3",
        "AA": "#cfe2f3", "AAA": "#d9d2e9", "AAAA": "#cccccc",
    }
    page = client.get("/club/fmc/manage/standards/new")
    assert page.status_code == 200
    editor = json.loads(re.search(r'<script type="application/json" data-standard-editor>(.*?)</script>', page.text, re.S).group(1))
    assert editor["palette"] == [{"label": label, "color": color} for label, color in expected.items()]
    workspace_colors = {swatch["color"] for swatch in workspace_color_palette()}
    for label, color in expected.items():
        assert color in workspace_colors
        assert editor["appearance_defaults"][label] == {"color": color, "bold": False, "italic": False, "underline": False}
        assert AchievementAppearance.for_label(label).foreground == "16140F"
    references = client.get("/club/fmc/api/v1/standards").json["data"]["standards"]
    for group in references:
        for cut in group["standards"]:
            assert cut["appearance"]["color"] == expected[cut["label"]]
    payload = custom_payload()
    payload["tables"][0]["rows"] = [
        {"label": label, "times": {"50 FR": str(40 - index)}}
        for index, label in enumerate(expected)
    ]
    created = command(client, token, "POST", "", payload)
    assert created.status_code == 201
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    detail = standard_set_detail(connection, created.json["data"]["standard_set_id"])
    rows = detail["tables"][0]["rows"]
    assert {
        row["label"]: AchievementAppearance.from_value(row.get("appearance"), row["label"]).color
        for row in rows
    } == expected
    from flask import request
    with app.test_request_context("/club/fmc/"):
        request.environ["swimresults.club_slug"] = "fmc"
        displayed = custom_standard_rows(["11"], "F", ["50 FR"], "SCY")
        assert {
            row["label"].split(" · ")[0]: row["appearance"]["color"]
            for row in displayed
        } == expected
    connection.close()


def test_compiled_standards_reused_between_requests_and_cannot_be_mutated(manager):
    from flask import request
    from swimresults.platform.request_db import get_results_db
    from swimresults.results.standards.loader import load_national_standards
    from swimresults.results.standards.service import standard_candidates

    _, app, client, token = manager
    command(client, token, "POST", "", custom_payload())
    queries = []
    for visit in range(2):
        with app.test_request_context("/club/fmc/"):
            request.environ["swimresults.club_slug"] = "fmc"
            get_results_db().set_trace_callback(queries.append)
            row = next(row for row in standard_candidates(11, "F", "50 FR", "SCY")
                       if row["label"] == "State")
            assert row["seconds"] == 28.5
            row["appearance"]["color"] = "#123456"
            row["seconds"] = 1
            lookup = load_national_standards(gender="Female", event="50 FR", course="SCY")
            target = next(row for row in lookup[("11", "Female", "50 FR", "SCY")]
                          if row["label"] == "State")
            assert target["appearance"]["color"] != "#123456"
            target["seconds"] = 2
        if visit == 0:
            queries.clear()
    assert not any("FROM main.time_standards" in query or "FROM standard_tables" in query
                   for query in queries)


def test_standards_rollback_cannot_poison_later_committed_epoch(manager):
    from flask import request
    from swimresults.platform.request_db import get_results_db
    from swimresults.results.standards.service import standard_candidates

    fixture, app, client, token = manager
    created = command(client, token, "POST", "", custom_payload()).json["data"]
    revised = custom_payload()["tables"][0]["rows"]
    revised[0]["times"]["50 FR"] = "27.00"
    with app.test_request_context("/club/fmc/"):
        request.environ["swimresults.club_slug"] = "fmc"
        connection = get_results_db()
        connection.execute("UPDATE standard_tables SET rows_json=? WHERE standard_set_id=?",
                           (json.dumps(revised), created["standard_set_id"]))
        assert next(row["seconds"] for row in standard_candidates(11, "F", "50 FR", "SCY")
                    if row["label"] == "State") == 27
        connection.rollback()
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    revised[0]["times"]["50 FR"] = "26.00"
    connection.execute("UPDATE standard_tables SET rows_json=? WHERE standard_set_id=?",
                       (json.dumps(revised), created["standard_set_id"]))
    connection.commit()
    connection.close()
    with app.test_request_context("/club/fmc/"):
        request.environ["swimresults.club_slug"] = "fmc"
        assert next(row["seconds"] for row in standard_candidates(11, "F", "50 FR", "SCY")
                    if row["label"] == "State") == 26



def test_independent_standard_caches_observe_reference_and_appearance_edits(manager):
    from swimresults.results.standards.cache import StandardsCache

    fixture, _, client, token = manager
    created = command(client, token, "POST", "", custom_payload()).json["data"]
    connections = [connect_results_db(fixture.db_path, club_slug="fmc") for _ in range(2)]
    caches = [StandardsCache(), StandardsCache()]
    key = ("11", "Female", "50 FR", "SCY")
    try:
        original = [cache.resolve(connection) for cache, connection in zip(caches, connections)]
        for snapshot in original:
            with pytest.raises(TypeError):
                snapshot.national[key][0]["appearance"]["color"] = "#123456"
        rows = custom_payload()["tables"][0]["rows"]
        rows[0].update(times={"50 FR": "27.00"}, appearance={"color": "#123456", "italic": True})
        connections[0].execute("UPDATE standard_tables SET rows_json=? WHERE standard_set_id=?",
                               (json.dumps(rows), created["standard_set_id"]))
        connections[0].execute("UPDATE main.time_standards SET seconds=seconds+0.01 WHERE standard_id=(SELECT MIN(standard_id) FROM main.time_standards)")
        connections[0].commit()
        for cache, connection, previous in zip(caches, connections, original):
            fresh = cache.resolve(connection)
            assert fresh is not previous
            assert fresh.rows != previous.rows
            assert len(cache._entries) == 1
            state = next(row for row in fresh.national[key] if row["label"] == "State")
            assert state["seconds"] == 27
            assert state["appearance"]["color"] == "#123456"
            assert state["appearance"]["italic"] is True
        from swimresults.platform.club_namespace import install_club_namespace
        install_club_namespace(connections[1], "rise", include_results_tables=True, include_hy3_tables=True)
        assert all(row.get("source") != created["standard_set_id"] for row in caches[1].resolve(connections[1]).rows)
    finally:
        for connection in connections:
            connection.close()


def test_standards_cache_reads_one_snapshot_during_concurrent_commit(manager, monkeypatch):
    from swimresults.results.standards.cache import StandardsCache
    from swimresults.results.standards import repository

    fixture, _, _, _ = manager
    reader = connect_results_db(fixture.db_path, club_slug="fmc")
    writer = connect_results_db(fixture.db_path, club_slug="fmc")
    reference_rows = repository.reference_rows
    from swimresults.shared.standard_applicability import comparison_season
    from swimresults.results.standards.service import list_standard_sets
    from swimresults.shared.standard_applicability import StandardApplicability
    enabled_sources = {source for item in list_standard_sets(reader) if item["enabled"] and StandardApplicability.from_value(item).contains(comparison_season()) for source in item.get("sources", [])}
    before = [row for row in reference_rows(reader) if row["source"] in enabled_sources]
    changed = False

    def interleave(connection, source=None):
        nonlocal changed
        if not changed:
            changed = True
            writer.execute("UPDATE main.time_standards SET seconds=seconds+1")
            writer.commit()
        return reference_rows(connection, source)

    monkeypatch.setattr(repository, "reference_rows", interleave)
    try:
        cache = StandardsCache()
        initial = cache.resolve(reader)
        assert [{key: value for key, value in row.items() if not key.startswith("_")} for row in initial.rows] == before
        updated = cache.resolve(reader)
        assert [{key: value for key, value in row.items() if not key.startswith("_")} for row in updated.rows] == [row for row in reference_rows(writer) if row["source"] in enabled_sources]
        assert updated is not initial
    finally:
        reader.close()
        writer.close()


def test_standards_cache_older_reader_cannot_replace_current_revision(manager, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    from threading import Event, current_thread

    from swimresults.results.standards.cache import StandardsCache
    from swimresults.results.standards import repository

    fixture, _, _, _ = manager
    cache = StandardsCache()
    identity = repository.standards_identity
    identity_read, resume = Event(), Event()
    owner = current_thread()

    def pause_old_reader(connection):
        result = identity(connection)
        if current_thread() is not owner:
            identity_read.set()
            assert resume.wait(10)
        return result

    def read_old_revision():
        with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as connection:
            return cache.resolve(connection)

    monkeypatch.setattr(repository, "standards_identity", pause_old_reader)
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as connection, ThreadPoolExecutor(max_workers=1) as worker:
        pending = worker.submit(read_old_revision)
        try:
            assert identity_read.wait(10)
            connection.execute("UPDATE main.time_standards SET seconds=seconds+1")
            connection.commit()
            latest = cache.resolve(connection)
        finally:
            resume.set()
        old = pending.result(timeout=10)
        assert old.rows != latest.rows
        assert len(cache._entries) == 1
        assert cache.resolve(connection) is latest


def test_concurrent_cold_reads_share_snapshot_and_season_view(manager, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    from threading import Barrier

    from swimresults.results.standards.cache import StandardsCache
    from swimresults.results.standards import repository
    from swimresults.shared.standard_applicability import comparison_season

    fixture, _, _, _ = manager
    cache = StandardsCache()
    identity = repository.standards_identity
    identity_read, snapshot_ready = Barrier(4), Barrier(4)

    def align_readers(connection):
        result = identity(connection)
        identity_read.wait(timeout=10)
        return result

    def read(_):
        with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as connection:
            snapshot = cache.resolve(connection)
            snapshot_ready.wait(timeout=10)
            return snapshot, snapshot.for_season(comparison_season())

    monkeypatch.setattr(repository, "standards_identity", align_readers)
    with ThreadPoolExecutor(max_workers=4) as workers:
        responses = list(workers.map(read, range(4)))
    snapshot, view = responses[0]
    assert all(s is snapshot and v is view for s, v in responses)
    assert view.national and view.illinois


def test_warm_cache_hit_does_not_wait_for_another_club_to_compile(manager, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    from threading import Event

    from swimresults.results.standards.cache import StandardsCache, StandardsSnapshot

    fixture, _, _, _ = manager
    cache = StandardsCache()
    build = StandardsSnapshot.build
    compiling, release = Event(), Event()

    def read(club):
        with closing(connect_results_db(fixture.db_path, club_slug=club)) as connection:
            return cache.resolve(connection)

    expected = read("fmc")

    def pause_build(cls, connection):
        compiling.set()
        assert release.wait(10)
        return build(connection)

    monkeypatch.setattr(StandardsSnapshot, "build", classmethod(pause_build))
    with ThreadPoolExecutor(max_workers=2) as workers:
        pending = workers.submit(read, "rise")
        try:
            assert compiling.wait(10)
            assert workers.submit(read, "fmc").result(timeout=2) is expected
        finally:
            release.set()
        assert pending.result(timeout=10) is not expected


def test_warm_season_view_does_not_wait_for_another_season_to_compile(manager, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    from threading import Event

    from swimresults.results.standards import service
    from swimresults.results.standards.cache import StandardsCache

    fixture, _, _, _ = manager
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as connection:
        snapshot = StandardsCache().resolve(connection)
    expected = snapshot.for_season(30)
    rows_for_season = service.rows_for_season
    compiling, release = Event(), Event()

    def pause_build(rows, season_id):
        compiling.set()
        assert release.wait(10)
        return rows_for_season(rows, season_id)

    monkeypatch.setattr(service, "rows_for_season", pause_build)
    with ThreadPoolExecutor(max_workers=3) as workers:
        pending = workers.submit(snapshot.for_season, 29)
        try:
            assert compiling.wait(10)
            same_season = workers.submit(snapshot.for_season, 29)
            assert workers.submit(snapshot.for_season, 30).result(timeout=2) is expected
        finally:
            release.set()
        assert pending.result(timeout=10) is same_season.result(timeout=10)


def test_reference_catalog_does_not_read_archive_without_corrections(manager, monkeypatch):
    from contextlib import closing

    from swimresults.results.standards import history
    from swimresults.results.standards.cache import StandardsCache

    fixture, _, _, _ = manager
    published_editions = history.published_editions
    reads = []

    def record_read():
        reads.append(True)
        return published_editions()

    monkeypatch.setattr(history, "published_editions", record_read)
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as connection:
        snapshot = StandardsCache().resolve(connection)
    assert ("15-16", "Female", "100 FR", "SCY") in snapshot.catalog_events
    assert not reads


def test_standards_cache_bounds_entries_and_separates_copied_databases(manager, tmp_path):
    from swimresults.results.standards.cache import StandardsCache

    fixture, _, _, _ = manager
    copied = tmp_path / "copied.sqlite"
    source = connect_results_db(fixture.db_path, club_slug="fmc")
    with sqlite3.connect(copied) as destination:
        source.backup(destination)
    other = connect_results_db(copied, club_slug="fmc")
    cache = StandardsCache(maxsize=2)
    try:
        first = cache.resolve(source)
        second = cache.resolve(other)
        assert first is not second
        assert first.rows == second.rows
        source.execute("UPDATE main.time_standards SET seconds=seconds+1")
        source.commit()
        third = cache.resolve(source)
        assert third.rows != second.rows
        assert len(cache._entries) == 2
        assert cache.resolve(other) is second
        other.execute("UPDATE main.time_standards SET seconds=seconds+2")
        other.commit()
        assert cache.resolve(other).rows != third.rows
    finally:
        source.close()
        other.close()


def test_standards_epoch_upgrade_is_additive_atomic_and_new_club_safe(manager):
    from swimresults.platform.schema import migrate_database
    from swimresults.platform.migrations import _execute_migration_sql
    from swimresults.platform.shared_schema import GLOBAL_SPECS
    from swimresults.platform.club_namespace import provision_club_namespace
    from swimresults.shared.paths import MIGRATIONS_DIR
    from tests._test_data import restore_pre_standards_cache_schema

    fixture, _, _, _ = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    restore_pre_standards_cache_schema(connection)
    names = [row[0] for row in connection.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name!='schema_version' AND name NOT LIKE 'sqlite_%'")]
    before = {name: [tuple(row) for row in connection.execute(f'SELECT * FROM main."{name}" ORDER BY rowid')] for name in names}
    migration = (MIGRATIONS_DIR / "1.16.0+040_individual_times_cache.sql").read_text()
    with pytest.raises(sqlite3.OperationalError):
        _execute_migration_sql(connection, migration + "SELECT * FROM missing_table;", 40)
    assert not connection.execute("SELECT 1 FROM main.sqlite_master WHERE name IN ('standards_state','source_swimmer_lookup') OR name LIKE 'standards_epoch_%'").fetchall()
    _execute_migration_sql(connection, migration, 40)
    assert {name: [tuple(row) for row in connection.execute(f'SELECT * FROM main."{name}" ORDER BY rowid')] for name in names} == before
    state = tuple(connection.execute("SELECT * FROM standards_state").fetchone())
    assert len(state[1]) == 32 and state[2] == 0
    assert [row[1] for row in connection.execute("PRAGMA table_info(standards_state)")] == list(GLOBAL_SPECS[0].columns)
    assert len(connection.execute("SELECT name FROM main.sqlite_master WHERE type='trigger' AND name LIKE 'standards_epoch_%'").fetchall()) == 9
    assert migrate_database(connection) == LATEST_SCHEMA_VERSION - 40
    provision_club_namespace(connection, "rise", include_results_tables=True, include_hy3_tables=True)
    assert tuple(connection.execute("SELECT * FROM standards_state").fetchone()) == (*state[:2], connection.execute("SELECT count(*) FROM time_standards").fetchone()[0])
    assert migrate_database(connection) == 0
    assert not connection.execute("PRAGMA foreign_key_check").fetchall()
    connection.close()



def test_epoch_covers_all_storage_mutations_and_cascades(manager):
    fixture, _, _, _ = manager
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    def epoch():
        return connection.execute("SELECT epoch FROM standards_state").fetchone()[0]
    initial = epoch()
    from swimresults.results.standards.repository import COLUMNS
    columns = ",".join(COLUMNS)
    connection.execute(f"INSERT INTO main.time_standards({columns}) SELECT {columns} FROM main.time_standards LIMIT 1")
    standard_id = connection.execute("SELECT MAX(standard_id) FROM main.time_standards").fetchone()[0]
    assert epoch() == initial + 1
    connection.execute("UPDATE main.time_standards SET seconds=seconds WHERE standard_id=?", (standard_id,))
    assert epoch() == initial + 2
    connection.execute("DELETE FROM main.time_standards WHERE standard_id=?", (standard_id,))
    assert epoch() == initial + 3
    connection.execute("INSERT INTO standard_sets(standard_set_id,name) VALUES ('epoch-test','Epoch test')")
    assert epoch() == initial + 4
    connection.execute("UPDATE standard_sets SET enabled=0 WHERE standard_set_id='epoch-test'")
    assert epoch() == initial + 5
    connection.execute("INSERT INTO standard_tables VALUES ('epoch-test','11','F','SCY','[]')")
    assert epoch() == initial + 6
    connection.execute("UPDATE standard_tables SET rows_json='[]' WHERE standard_set_id='epoch-test'")
    assert epoch() == initial + 7
    connection.execute("DELETE FROM standard_sets WHERE standard_set_id='epoch-test'")
    assert epoch() == initial + 9
    assert not connection.execute("SELECT * FROM standard_tables WHERE standard_set_id='epoch-test'").fetchall()
    connection.rollback()
    assert epoch() == initial
    connection.close()



def test_standards_cache_never_reuses_memory_databases():
    from tests._test_data import init_db
    from swimresults.results.standards.cache import StandardsCache

    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    init_db(connection)
    cache = StandardsCache()
    first = cache.resolve(connection)
    second = cache.resolve(connection)
    assert first is not second
    assert first.rows == second.rows
    assert not cache._entries
    connection.close()


def test_standards_cache_distinguishes_replaced_database_file(manager, tmp_path):
    from swimresults.results.standards.cache import StandardsCache

    fixture, _, _, _ = manager
    target = tmp_path / "target.sqlite"
    replacement = tmp_path / "replacement.sqlite"
    with sqlite3.connect(fixture.db_path) as source:
        for path in (target, replacement):
            with sqlite3.connect(path) as destination:
                source.backup(destination)
    cache = StandardsCache()
    connection = connect_results_db(target, club_slug="fmc")
    first = cache.resolve(connection)
    connection.close()
    replacement.replace(target)
    connection = connect_results_db(target, club_slug="fmc")
    try:
        second = cache.resolve(connection)
        assert first is not second
        assert first.rows == second.rows
    finally:
        connection.close()



def test_reference_catalog_and_custom_validation_refresh_in_each_worker(manager):
    from flask import request
    from swimresults.results.standards import cache, repository
    from swimresults.results.standards.service import validate_standard_tables

    fixture, app, _, _ = manager
    caches = [cache.StandardsCache(), cache.StandardsCache()]
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    original_cache = cache._cache
    def catalog(worker):
        cache._cache = worker
        with app.test_request_context("/club/fmc/"):
            request.environ["swimresults.club_slug"] = "fmc"
            return {row["event_key"] for row in individual_event_catalog("SCY")}
    try:
        for worker in caches:
            assert "75 FR" not in catalog(worker)
        row = next(row for row in repository.reference_rows(connection)
                   if row["family"] == "national" and row["course"] == "SCY")
        repository.insert_rows(connection, [{**row, "event": "75 FR"}])
        connection.commit()
        for worker in caches:
            assert "75 FR" in catalog(worker)
            cache._cache = worker
            with app.test_request_context("/club/fmc/"):
                request.environ["swimresults.club_slug"] = "fmc"
                payload = custom_payload()
                payload["tables"][0]["rows"][0]["times"] = {"75 FR": "50.00"}
                assert validate_standard_tables(payload["tables"])[0]["rows"][0]["times"] == {"75 FR": "50.00"}
    finally:
        cache._cache = original_cache
        connection.close()


@pytest.mark.parametrize('method', ['PUT', 'PATCH'])
def test_global_scope_rejects_season_edits_through_direct_api(manager, method):
    fixture, _, client, token = manager
    connection = connect_results_db(fixture.db_path, club_slug='fmc')
    item = next(item for item in list_standard_sets(connection) if item['scope'] == 'global')
    before = connection.execute('SELECT * FROM main.time_standards ORDER BY standard_id').fetchall()
    response = command(client, token, method, '/' + item['standard_set_id'],
                       {'revision': item['revision'], 'enabled': True, 'scope': 'club', 'applies_from_season': 1})
    assert response.status_code == 403
    assert response.json['error']['code'] == 'read_only'
    assert connection.execute('SELECT * FROM main.time_standards ORDER BY standard_id').fetchall() == before
    connection.close()
