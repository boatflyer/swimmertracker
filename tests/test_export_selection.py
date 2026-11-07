from contextlib import ExitStack
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

from swimresults.platform.database import connect_results_db
from swimresults.results.exports import service as exports
from swimresults.results.groups import service as groups, web
from swimresults.results.personal_bests.repository import upsert_manual_result
from tests.test_cleanup_workflows import populated
from tests.test_club_standards import manager, command, custom_payload


@pytest.fixture
def export_roster(populated):
    fixture, app, client = populated
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("UPDATE swimmers SET swimmer_age=11 WHERE swimmer_id=1")
        connection.execute("UPDATE swimmers SET gender='F',swimmer_age=12,last_error=NULL WHERE swimmer_id=2")
        connection.execute("""INSERT INTO swimmers(swimmer_id,name,gender,swimmer_age,roster_page,roster_url,swimmer_url,last_seen_at)
            VALUES (3,'Senior Boy','M',16,0,'','','2026-01-01')""")
        upsert_manual_result(connection, swimmer_id=1, season_id=28, event_course="Y", event_distance=100,
                             event_stroke="1", time_text="51.00", time_seconds=51, timestamp="2026-01-01", actor="test")
        connection.execute("""INSERT INTO results(swimmer_id,meet_id,season_id,swimmer_age,event_age,event_id,event_name,
            event_course,event_distance,event_stroke,num_legs,round_name,time_text,time_seconds,flags,source_url)
            SELECT swimmer_id,meet_id,season_id,swimmer_age,'11-12','dq','100 Y Free',event_course,event_distance,
                event_stroke,num_legs,'FIN','40.00',40,'DQ','dq.hy3' FROM results WHERE origin='official' AND event_stroke='1'""")
        connection.execute("""INSERT INTO planned_meets(name,start_date,season_id,course,status,created_at,created_by,updated_at)
            VALUES ('Entry only','2026-03-20',29,'Y','scheduled','2026-01-01','test','2026-01-01')""")
        meet_id = connection.execute("SELECT planned_meet_id FROM planned_meets WHERE name='Entry only'").fetchone()[0]
        connection.execute("""INSERT INTO planned_meet_entries(planned_meet_id,swimmer_id,event_key,entry_status,updated_at,updated_by)
            VALUES (?,2,'100 FR','entered','2026-01-01','test')""", (meet_id,))
    fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1, 2, 3))
    token = fixture._csrf_token(client, "/club/fmc/spreadsheet")
    return fixture, app, client, {"csrf_token": token, "season_id": "29", "course": "Y", "gender": "F", "age_group": "11"}


def test_selected_export_loads_each_category_once_and_only_projects_selected_context(export_roster):
    _, _, client, form = export_roster
    with ExitStack() as stack:
        counters = {}
        for module, names in (
            (exports, ("fetch_export_tab_specs", "load_group_times_data", "project_group_times_payload", "_export_cut_rows")),
            (groups, ("fetch_spreadsheet_rows", "fetch_previous_best_rows", "fetch_spreadsheet_planned_meets", "fetch_spreadsheet_planned_entries")),
        ):
            for name in names:
                counters[name] = stack.enter_context(patch.object(module, name, wraps=getattr(module, name)))
        stack.enter_context(patch.object(web, "build_spreadsheet_payload", side_effect=AssertionError("Discarded UI payload")))
        stack.enter_context(patch.object(groups, "fetch_spreadsheet_roster_rows", side_effect=AssertionError("Roster already loaded")))
        response = client.post("/club/fmc/spreadsheet/export/results/xlsx", data={**form, "export_group": ["F|11-12", "F|11", "F|11-12", "malformed"]})
        assert response.status_code == 200
        for name in ("fetch_export_tab_specs", "load_group_times_data", "project_group_times_payload", "fetch_spreadsheet_rows",
                     "fetch_previous_best_rows", "fetch_spreadsheet_planned_meets", "fetch_spreadsheet_planned_entries"):
            assert counters[name].call_count == 1, name
        projection = counters["project_group_times_payload"].call_args.args[1]
        assert projection.gender == "F" and projection.age_groups == ("11-12",)
        assert counters["_export_cut_rows"].call_count == 2

    book = load_workbook(BytesIO(response.data))
    assert book.sheetnames == ["Girls 11", "Girls 12"]
    assert "2025-2026_Short_Course-Y.xlsx" in response.headers["Content-Disposition"]
    for sheet in book:
        rows = list(sheet.values)
        columns = next(row for row in rows if row[0] == "Athlete")
        free = columns.index("100 FR")
        spring = next(row for row in rows if row[1] == "Spring Invite")
        entry = next(row for row in rows if row[1] == "Entry only")
        previous = next(row for row in rows if row[1] == "Previous Best")
        assert spring[free] == ("52.10" if sheet.title == "Girls 11" else None)
        assert entry[free] == ("X" if sheet.title == "Girls 12" else None)
        assert previous[free] == ("51.00" if sheet.title == "Girls 11" else None)
        assert all("40.00" not in row for row in rows)


def test_disjoint_all_group_and_current_view_csv_paths(export_roster):
    _, _, client, form = export_roster
    response = client.post("/club/fmc/spreadsheet/export/results/xlsx", data={**form, "export_group": ["M|15-16", "F|12"]})
    assert load_workbook(BytesIO(response.data)).sheetnames == ["Girls 12", "Boys 16"]
    response = client.post("/club/fmc/spreadsheet/export/results/xlsx", data=form)
    assert load_workbook(BytesIO(response.data)).sheetnames == ["Girls 11", "Girls 12", "Boys 16"]
    response = client.post("/club/fmc/spreadsheet/export/results/csv", data={**form, "export_group": "F|12"})
    with ZipFile(BytesIO(response.data)) as archive:
        assert archive.namelist() == ["Girls 12.csv"]
        text = archive.read("Girls 12.csv").decode("utf-8-sig")
        assert 'Ben Sample,Previous Best' in text and ',Entry only,' in text and ',X' in text
        assert 'Alice Example' not in text and '52.10' not in text
    with patch.object(web, "build_spreadsheet_payload", wraps=web.build_spreadsheet_payload) as payload, \
         patch.object(exports, "load_group_times_data", side_effect=AssertionError("Grouped pipeline")):
        response = client.post("/club/fmc/spreadsheet/export/results/csv", data=form)
        assert response.status_code == 200 and payload.call_count == 1
        assert response.mimetype == "text/csv"
        assert '52.10' in response.data.decode("utf-8-sig")


def test_all_tabs_share_one_load_and_project_only_distinct_contexts(export_roster):
    _, _, client, form = export_roster
    with ExitStack() as stack:
        counters = {}
        for module, names in (
            (exports, ("fetch_export_tab_specs", "load_group_times_data", "project_group_times_payload")),
            (groups, ("fetch_spreadsheet_rows", "fetch_previous_best_rows", "fetch_spreadsheet_planned_meets", "fetch_spreadsheet_planned_entries")),
        ):
            for name in names:
                counters[name] = stack.enter_context(patch.object(module, name, wraps=getattr(module, name)))
        response = client.post("/club/fmc/spreadsheet/export/results/xlsx", data=form)
        assert response.status_code == 200
        for name, counter in counters.items():
            assert counter.call_count == (2 if name == "project_group_times_payload" else 1), name
        assert [(call.args[1].gender, call.args[1].age_groups) for call in counters["project_group_times_payload"].call_args_list] == [
            ("F", ("11-12",)), ("M", ("15-16",)),
        ]


@pytest.mark.parametrize("changes,format_name", [
    ({"export_group": ""}, "xlsx"), ({"export_group": "nonsense"}, "xlsx"),
    ({"export_group": ["M|banana", "X|11", "F|11|extra"]}, "csv"),
    ({"export_group": "M|9 & under"}, "xlsx"),
    ({"season_id": "999"}, "xlsx"), ({"season_id": ""}, "xlsx"),
    ({"season_id": "invalid"}, "xlsx"), ({"course": "invalid"}, "xlsx"),
    ({"gender": "X"}, "xlsx"), ({"age_group": "invalid"}, "xlsx"), ({}, "pdf"),
])
def test_invalid_exports_never_load_or_project_history(export_roster, changes, format_name):
    _, _, client, form = export_roster
    with patch.object(exports, "load_group_times_data", side_effect=AssertionError("Invalid selection loaded history")), \
         patch.object(exports, "project_group_times_payload", side_effect=AssertionError("Invalid selection projected")):
        response = client.post(f"/club/fmc/spreadsheet/export/results/{format_name}", data={**form, **changes})
    assert response.status_code == 400


def test_exact_coach_scope_filters_tabs_before_history_and_honors_live_edits(export_roster):
    fixture, _, client, form = export_roster
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("UPDATE coach_accounts SET scope_gender='F',scope_age_group='12' WHERE club_slug='fmc'")
    response = client.post("/club/fmc/spreadsheet/export/results/xlsx", data=form)
    assert load_workbook(BytesIO(response.data)).sheetnames == ["Girls 12"]
    with patch.object(exports, "load_group_times_data", side_effect=AssertionError("Unauthorized load")):
        for groups_requested in (["M|15-16"], ["F|11"], ["invalid"]):
            response = client.post("/club/fmc/spreadsheet/export/results/xlsx", data={**form, "export_group": groups_requested})
            assert response.status_code == 400
    response = client.post("/club/fmc/spreadsheet/export/results/xlsx", data={**form, "export_group": ["M|15-16", "F|11-12"]})
    assert load_workbook(BytesIO(response.data)).sheetnames == ["Girls 12"]
    with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
        connection.execute("UPDATE coach_accounts SET scope_age_group='11' WHERE club_slug='fmc'")
    response = client.post("/club/fmc/spreadsheet/export/results/xlsx", data=form)
    assert load_workbook(BytesIO(response.data)).sheetnames == ["Girls 11"]


def test_empty_export_csrf_and_family_access_fail_before_loading(export_roster):
    fixture, app, client, form = export_roster
    with patch.object(exports, "load_group_times_data", side_effect=AssertionError("Forbidden load")):
        assert client.post("/club/fmc/spreadsheet/export/results/xlsx", data={**form, "csrf_token": "wrong"}).status_code == 400
        with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
            connection.execute("DELETE FROM team_roster_members")
        assert client.post("/club/fmc/spreadsheet/export/results/xlsx", data=form).status_code == 400
        created = client.post("/club/fmc/share-links", data={"csrf_token": form["csrf_token"], "label": "Family", "expires_hours": "24", "share_scope": "spreadsheet_all"}, follow_redirects=True)
        import re
        path = re.search(r"/club/fmc/share/access/[A-Za-z0-9_-]+", created.text).group(0)
        parent = app.test_client()
        assert parent.get(path).status_code == 302
        parent_token = fixture._csrf_token(parent, "/club/fmc/spreadsheet")
        assert parent.post("/club/fmc/spreadsheet/export/results/xlsx", data={**form, "csrf_token": parent_token}).status_code == 403


def test_same_band_tabs_keep_exact_custom_standards_and_appearance(export_roster, manager):
    _, _, client, form = export_roster
    _, _, _, token = manager
    for age, seconds, color in (("11", "55.00", "#177e89"), ("12", "59.00", "#882255")):
        payload = custom_payload(age)
        payload["name"] = f"Age {age}"
        payload["tables"][0]["rows"] = [{"label": f"Only {age}", "times": {"100 FR": seconds}, "appearance": {"color": color, "bold": True, "italic": True, "underline": True}}]
        assert command(client, token, "POST", "", payload).status_code == 201
    response = client.post("/club/fmc/spreadsheet/export/results/xlsx", data={**form, "export_group": "F|11-12"})
    book = load_workbook(BytesIO(response.data))
    assert book.sheetnames == ["Girls 11", "Girls 12"]
    for age, expected, absent, color in (("11", "55.00", "Only 12", "00177E89"), ("12", "59.00", "Only 11", "00882255")):
        sheet = book[f"Girls {age}"]
        rows = list(sheet)
        header = next(row for row in rows if row[0].value == "Athlete")
        free = next(cell.column for cell in header if cell.value == "100 FR")
        standard = next(row for row in rows if str(row[1].value).startswith(f"Only {age}"))
        assert not any(str(row[1].value).startswith(absent) for row in rows)
        assert standard[free - 1].value == expected
        cell = standard[free - 1]
        assert cell.fill.fgColor.rgb.upper() == color
        assert cell.font.bold and cell.font.italic and cell.font.underline == "single"
