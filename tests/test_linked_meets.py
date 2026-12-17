import csv
import io
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

from swimresults.platform.database import connect_results_db
from swimresults.platform.schema import LATEST_SCHEMA_VERSION, migrate_database
from swimresults.results.groups.service import build_spreadsheet_payload
from swimresults.shared.meet_filters import resolve_standard_rule
from tests.test_cleanup_workflows import populated
from tests.test_submission_api import BASE, headers, upload
from tests.test_webapp import build_b1_line, build_result_swimmer_lines
from swimresults.imports.worker import process_next
from swimresults.meets.repository import create_planned_meet, link_imported_meet
from swimresults.meets.service import validate_meet_form
from swimresults.athletes.repository import fetch_swimmer_detail_results
from swimresults.platform.club_namespace import install_club_namespace


TITLE = '2026 FMC Red, White, Blue Intersquad'


@pytest.fixture
def meet_entry_snapshot(populated):
    fixture, app, client = populated
    with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
        connection.execute("UPDATE swimmers SET gender='M',swimmer_age=12,last_error=NULL WHERE swimmer_id=2")
        for swimmer_id, name in ((3,'Relay Only'),(4,'Malformed Only'),(5,'Coach Only'),(6,'Archived Only'),(7,'Outside Roster'),(8,'Blank Eight')):
            connection.execute("""INSERT INTO swimmers(swimmer_id,name,gender,swimmer_age,roster_page,roster_url,swimmer_url,last_seen_at)
                VALUES (?,?,'F',15,0,'','','2026-01-01')""", (swimmer_id,name))
        for swimmer_id, distance, stroke, legs, source, event_id in (
            (1,100,'1',1,'second.hy3','duplicate'), (1,50,'1',1,'second.hy3','sprint'),
            (1,200,'1',1,'unlinked.hy3','other-source'), (3,100,'1',4,'relay.hy3','relay'),
            (4,100,'9',1,'relay.hy3','unknown'), (4,None,'1',1,'relay.hy3','missing'),
            (6,100,'1',1,'relay.hy3','archived'), (7,100,'1',1,'relay.hy3','outside'),
        ):
            connection.execute("""INSERT INTO results(swimmer_id,meet_id,season_id,swimmer_age,event_age,event_id,event_name,
                event_course,event_distance,event_stroke,num_legs,round_name,time_text,time_seconds,source_url)
                VALUES (?,10,29,15,'15-16',?,'Test event','Y',?,?,?,'FIN','51.00',51,?)""",
                (swimmer_id,event_id,distance,stroke,legs,source))
        meet_id = create_planned_meet(connection, validate_meet_form(
            {'name':'Entry snapshot','start_date':'2026-03-18','course':'Y'}, timestamp='2026-01-01', actor='test'))
        for source in ('https://example.com/api','second.hy3','relay.hy3','second.hy3'):
            link_imported_meet(connection, planned_meet_id=meet_id, imported_meet_id=10,
                               source_file=source, linked_at='2026-01-01', actor='test')
        other_id = create_planned_meet(connection, validate_meet_form(
            {'name':'Other source','start_date':'2026-03-18','course':'Y'}, timestamp='2026-01-01', actor='test'))
        link_imported_meet(connection, planned_meet_id=other_id, imported_meet_id=10,
                           source_file='unlinked.hy3', linked_at='2026-01-01', actor='test')
        for swimmer_id, key in ((1,'100 FR'),(5,'50 FR'),(5,'999 ZZ'),(6,'50 FR'),(7,'50 FR'),(2,'100 BK')):
            connection.execute("""INSERT INTO planned_meet_entries(planned_meet_id,swimmer_id,event_key,entry_status,updated_at,updated_by)
                VALUES (?,?,?,'entered','2026-01-01','test')""", (meet_id,swimmer_id,key))
        archive = connection.execute("SELECT team_roster_id FROM team_rosters WHERE roster_kind='archive'").fetchone()[0]
        connection.execute("INSERT INTO team_roster_members(team_roster_id,swimmer_id,added_at,added_by,updated_at,updated_by) VALUES (?,6,'2026-01-01','test','2026-01-01','test')", (archive,))
    fixture._configure_roster(season_id=29, course_type='short', swimmer_ids=(1,2,3,4,5,6,8))
    return fixture, app, client, meet_id


def test_meet_entry_snapshot_uses_only_exact_sources_and_preserves_the_roster(meet_entry_snapshot):
    _, _, client, meet_id = meet_entry_snapshot
    response = client.get(f'/club/fmc/api/v1/meets/{meet_id}/entry-sheet')
    assert response.status_code == 200 and 'no-store' in response.headers['Cache-Control']
    sheet = response.json['data']
    assert [row['name'] for row in sheet['swimmers']] == [
        'Blank Eight','Alice Example','Coach Only','Malformed Only','Relay Only','Ben Sample',
    ]
    flags = {row['swimmer_id']:(row['has_entries'],row['has_individual_result'],row['participated']) for row in sheet['swimmers']}
    assert flags == {1:(1,1,True),2:(0,0,False),3:(0,1,True),4:(0,1,True),5:(0,0,False),8:(0,0,False)}
    assert sheet['entries'] == [
        {'swimmer_id':1,'event_key':'100 BK'}, {'swimmer_id':1,'event_key':'100 FR'},
        {'swimmer_id':1,'event_key':'50 FR'},
    ]
    assert len(sheet['events']) == 18
    assert 'birth_date' not in response.text and '.hy3' not in response.text


def test_partial_results_replace_the_whole_plan_and_keep_dqs_only_in_entries(populated):
    from swimresults.meets.service import build_meet_entry_sheet, save_meet_entries

    fixture, _, client = populated
    fixture._configure_roster(season_id=29, course_type='short', swimmer_ids=(1,))
    with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
        meet_id = create_planned_meet(connection, validate_meet_form(
            {'name':'Partial file','start_date':'2026-03-18','course':'Y'}, timestamp='2026-01-01', actor='test'))
        old_sheet = build_meet_entry_sheet(connection, meet_id)
        plan = [{'swimmer_id': 1, 'event_key': key} for key in ('100 FR', '50 FR', '200 FR', '50 BK', '50 BR')]
        assert save_meet_entries(connection, old_sheet, plan, updated_at='2026-01-01', actor='test') == 5
        connection.execute("""INSERT INTO results(swimmer_id,meet_id,season_id,swimmer_age,event_age,event_id,event_name,
            event_course,event_distance,event_stroke,num_legs,round_name,time_text,time_seconds,flags,source_url)
            VALUES (1,10,29,15,'15-16','dq','50 Free','Y',50,'1',1,'FIN','22.00',22,'DQ','partial.hy3')""")
        link_imported_meet(connection, planned_meet_id=meet_id, imported_meet_id=10,
                           source_file='partial.hy3', linked_at='2026-03-18', actor='test')
        with pytest.raises(ValueError, match='read-only'):
            save_meet_entries(connection, old_sheet, plan, updated_at='2026-03-19', actor='test')
        assert connection.execute('SELECT * FROM planned_meet_entries WHERE planned_meet_id=?', (meet_id,)).fetchall() == []
        partial = build_meet_entry_sheet(connection, meet_id)
        assert partial['entries'] == [{'swimmer_id': 1, 'event_key': '50 FR'}]
        assert partial['swimmers'][0]['participated']
        connection.commit()
        report_url = '/club/fmc/api/v1/reports/group-times?season=29:Y&gender=F&age_group=15-16'
        response = client.get(report_url)
        assert response.status_code == 200
        athletes = response.json['data']['athletes']
        assert [athlete['swimmer_id'] for athlete in athletes] == [1]
        assert all(meet['planned_meet_id'] != meet_id for meet in athletes[0]['meets'])
        exported = client.post(
            '/club/fmc/spreadsheet/export/results/csv',
            data={'season_id': '29', 'gender': 'F', 'age_group': '15-16', 'course': 'Y'},
            headers=headers(client),
        )
        assert exported.status_code == 200
        rows = list(csv.reader(io.StringIO(exported.data.decode('utf-8-sig'))))
        assert any('Spring Invite' in row for row in rows)
        assert all('Partial file' not in row for row in rows)
        link_imported_meet(connection, planned_meet_id=meet_id, imported_meet_id=10,
                           source_file='https://example.com/api', linked_at='2026-03-19', actor='test')
        # Simulate stale pre-fix selections on an already linked meet.
        connection.executemany("""INSERT INTO planned_meet_entries(planned_meet_id,swimmer_id,event_key,entry_status,updated_at,updated_by)
            VALUES (?,1,?,'entered','2026-01-01','test')""", [(meet_id, row['event_key']) for row in plan])
        group = build_spreadsheet_payload(connection, season_id='29', gender='F', age_group='15-16', course='Y')
        meet = next(m for m in group['athletes'][0]['meets'] if m['planned_meet_id'] == meet_id)
        assert set(meet['cells']) == {'100 FR', '100 BK'}
        assert meet['cells']['100 FR']['time_text'] == '52.10'
    sheet = client.get(f'/club/fmc/api/v1/meets/{meet_id}/entry-sheet').json['data']
    assert sheet['can_view'] and not sheet['can_edit']
    assert sheet['meet']['entry_count'] == 3 and sheet['meet']['entered_swimmer_count'] == 1
    for fmt in ('csv', 'xlsx'):
        response = client.post(f'/club/fmc/spreadsheet/export/meet/{meet_id}/{fmt}', headers=headers(client))
        assert response.status_code == 200
        if fmt == 'csv':
            rows = csv.reader(io.StringIO(response.data.decode('utf-8-sig')))
        else:
            rows = load_workbook(io.BytesIO(response.data)).active.values
        row = next(row for row in rows if row[0] == 'Alice Example')
        assert {event['event_key'] for event, value in zip(sheet['events'], row[2:], strict=True) if value == 'X'} == {
            '100 FR', '100 BK', '50 FR',
        }


def test_meet_entry_snapshot_reads_linked_history_once(meet_entry_snapshot):
    from swimresults.meets.service import build_meet_entry_sheet
    fixture, _, _, meet_id = meet_entry_snapshot
    with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
        statements = []
        connection.set_trace_callback(statements.append)
        sheet = build_meet_entry_sheet(connection,meet_id)
        connection.set_trace_callback(None)
    assert len(sheet['swimmers']) == 6 and len(sheet['entries']) == 3
    history = [sql for sql in statements if 'FROM results' in sql or 'JOIN results result' in sql]
    assert len(history) == 1
    assert all('entry.swimmer_id = s.swimmer_id' not in sql for sql in statements)


def test_meet_entry_snapshot_handles_unlinked_meets_and_empty_authorized_rosters(meet_entry_snapshot):
    from swimresults.meets.service import build_meet_entry_sheet
    fixture, _, client, _ = meet_entry_snapshot
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        meet_id = create_planned_meet(connection,validate_meet_form(
            {'name':'No results','start_date':'2026-03-18','course':'Y'},timestamp='2026-01-01',actor='test'))
        statements = []
        connection.set_trace_callback(statements.append)
        empty = build_meet_entry_sheet(connection,meet_id,gender='M',age_groups=('18',))
        connection.set_trace_callback(None)
        assert empty['swimmers'] == empty['entries'] == []
        assert not any('FROM results' in sql for sql in statements)
    sheet = client.get(f'/club/fmc/api/v1/meets/{meet_id}/entry-sheet').json['data']
    assert len(sheet['swimmers']) == 6 and sheet['entries'] == []
    assert all(not row['participated'] for row in sheet['swimmers'])


def test_meet_entry_snapshot_matches_transfer_grants_by_the_local_source_contribution(populated):
    from swimresults.athletes.transfers.service import transfer_athlete
    from swimresults.meets.service import build_meet_entry_sheet
    from tests.test_shared_athletes import prepare_destination
    fixture, _, _ = populated
    values = prepare_destination(fixture)
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        transferred = transfer_athlete(connection,values,actor='test')
        install_club_namespace(connection,'rise',include_results_tables=True,include_hy3_tables=True)
        result = connection.execute('SELECT meet_id,source_url FROM results LIMIT 1').fetchone()
        meet_id = create_planned_meet(connection,validate_meet_form(
            {'name':'Transferred history','start_date':'2026-09-10','course':'Y'},timestamp='2026-09-01',actor='test'))
        link_imported_meet(connection,planned_meet_id=meet_id,imported_meet_id=result['meet_id'],
                           source_file='https://example.com/api',linked_at='2026-09-01',actor='test')
        unmatched = build_meet_entry_sheet(connection,meet_id)
        assert unmatched['entries'] == [] and not unmatched['swimmers'][0]['participated']
        link_imported_meet(connection,planned_meet_id=meet_id,imported_meet_id=result['meet_id'],
                           source_file=result['source_url'],linked_at='2026-09-01',actor='test')
        matched = build_meet_entry_sheet(connection,meet_id)
        assert matched['entries'] == [
            {'swimmer_id':transferred['swimmer_id'],'event_key':'100 BK'},
            {'swimmer_id':transferred['swimmer_id'],'event_key':'100 FR'},
        ]
        assert matched['swimmers'][0]['has_individual_result'] == 1 and matched['swimmers'][0]['participated']
        assert 'https://example.com/api' not in str(matched)


def test_meet_entries_keep_relay_participation_without_creating_individual_entries(populated):
    fixture, _, client = populated
    with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
        connection.execute("""INSERT INTO swimmers(swimmer_id,name,gender,swimmer_age,roster_page,roster_url,swimmer_url,last_seen_at)
            VALUES (3,'Relay Only','F',15,0,'','','2026-01-01')""")
        connection.execute("""INSERT INTO results(swimmer_id,meet_id,season_id,swimmer_age,event_age,event_id,event_name,
            event_course,event_distance,event_stroke,num_legs,round_name,time_text,time_seconds,source_url)
            VALUES (3,10,29,15,'15-16','relay-only','100 Y Free Relay','Y',100,'1',4,'FIN','51.00',51,'relay.hy3')""")
        meet_id = create_planned_meet(connection, validate_meet_form(
            {'name':'Relay participation','start_date':'2026-03-18','course':'Y'}, timestamp='2026-01-01', actor='test'))
        link_imported_meet(connection, planned_meet_id=meet_id, imported_meet_id=10,
                           source_file='relay.hy3', linked_at='2026-01-01', actor='test')
    fixture._configure_roster(season_id=29, course_type='short', swimmer_ids=(1,3))
    response = client.get(f'/club/fmc/api/v1/meets/{meet_id}/entry-sheet')
    assert response.status_code == 200
    sheet = response.json['data']
    assert [(row['name'], row['has_entries'], row['has_individual_result'], row['participated']) for row in sheet['swimmers']] == [
        ('Alice Example',0,0,False), ('Relay Only',0,1,True),
    ]
    assert sheet['entries'] == []


def test_hy3_link_rename_reimport_and_exports_keep_one_coach_owned_title(populated):
    fixture, app, client = populated
    connection = connect_results_db(fixture.db_path, club_slug='fmc')
    connection.execute("UPDATE swimmers SET gender='F',swimmer_age=15,last_error=NULL WHERE swimmer_id=2")
    connection.execute("INSERT INTO swimmers(swimmer_id,name,gender,swimmer_age,roster_page,roster_url,swimmer_url,last_seen_at) VALUES (3,'Blank Teammate','F',15,0,'','','2026-10-01')")
    connection.commit()
    fixture._configure_roster(season_id=30, course_type='short', swimmer_ids=(1, 2, 3))
    created = client.post('/club/fmc/api/v1/meets', json={
        'name': 'FMC Time Trial', 'start_date': '2026-10-02', 'end_date': '2026-10-03', 'course': 'Y',
    }, headers=headers(client))
    assert created.status_code == 201, created.json
    meet_id = created.json['data']['id']
    planned_cells = {1: ('50 FR', '100 BK', '100 FR', '200 FR', '500 FR'), 2: ('100 FR',)}
    entries_url = f'/club/fmc/api/v1/meets/{meet_id}/entries'
    planned_entries = [
        {'swimmer_id': swimmer_id, 'event_key': event}
        for swimmer_id, events in planned_cells.items()
        for event in events
    ]
    saved = client.post(entries_url, json={'entries': planned_entries}, headers=headers(client))
    assert saved.status_code == 200 and saved.json['data']['saved'] == 6
    report_url = '/club/fmc/api/v1/reports/group-times?season=30:Y&gender=F&age_group=15-16'
    before_upload = client.get(report_url)
    assert before_upload.status_code == 200
    for athlete in before_upload.json['data']['athletes']:
        row = next(meet for meet in athlete['meets'] if meet['planned_meet_id'] == meet_id)
        expected_events = planned_cells.get(athlete['swimmer_id'], ())
        assert row['participated'] == bool(expected_events)
        assert {event: cell['time_text'] for event, cell in row['cells'].items()} == dict.fromkeys(expected_events, 'X')
    content = '\n'.join([build_b1_line(name=TITLE, start_date='10022026', end_date='10032026'),
        *build_result_swimmer_lines(team_code='FMC', member_number='12345', first_name='Alice', last_name='Example', time_seconds=51.23)])

    def import_results(content):
        accepted = upload(client, content.encode('latin-1'))
        assert accepted.status_code == 202, accepted.json
        job_id = accepted.json['data']['submissions'][0]['id']
        assert process_next(fixture.db_path)
        review = client.get(f'{BASE}/{job_id}/review')
        source_key = review.json['data']['review']['review_rows'][0]['source_key']
        confirmed = client.post(f'{BASE}/{job_id}/confirm', json={
            'planned_meet_id': meet_id, 'create_meet': False, 'decisions': {source_key: 'match:1'},
        }, headers=headers(client, **{'If-Match': review.headers['ETag']}))
        assert confirmed.status_code == 202, confirmed.json
        assert process_next(fixture.db_path)
        assert client.get(f'{BASE}/{job_id}').json['data']['status'] == 'completed'

    def assert_display(name):
        payload = build_spreadsheet_payload(connection, season_id='30', gender='F', age_group='15-16', course='Y')
        assert {a['swimmer_id'] for a in payload['athletes']} == {1, 2, 3}
        rows = {a['swimmer_id']: next(m for m in a['meets'] if m['planned_meet_id'] == meet_id) for a in payload['athletes']}
        assert {m['meet_name'] for m in rows.values()} == {name}
        assert {event: cell['time_text'] for event, cell in rows[1]['cells'].items()} == {'100 FR': '51.23'}
        assert rows[2]['cells'] == {} and rows[2]['participated'] is False
        assert rows[3]['cells'] == {} and rows[3]['participated'] is False
        detail = client.get('/club/fmc/api/v1/athletes/1?roster_key=30:short').json['data']
        swim = next(r for r in detail['results'] if r['time_seconds'] == 51.23)
        assert swim['meet_name'] == name and swim['meet_date'] == '2026-10-02'
        assert 'source_meet_name' not in swim
        assert next(m for m in detail['available_meets'] if m['meet_id'] == swim['meet_id'])['name'] == name
        history = client.get('/club/fmc/api/v1/athletes/1?roster_key=30:short&include=history,standards').json['data']['history']
        assert next(r for r in history['swims'] if r['time_seconds'] == 51.23)['meet_name'] == name
        form = {'season_id': '30', 'gender': 'F', 'age_group': '15-16', 'course': 'Y'}
        csv_response = client.post('/club/fmc/spreadsheet/export/results/csv', data=form, headers=headers(client))
        assert csv_response.status_code == 200
        csv_rows = list(csv.reader(io.StringIO(csv_response.data.decode('utf-8-sig'))))
        assert sum(name in row for row in csv_rows) == 3
        assert all('X' not in row for row in csv_rows if name in row)
        for format_name in ('xlsx', 'csv'):
            response = client.post(f'/club/fmc/spreadsheet/export/results/{format_name}', data={**form, 'export_group': 'F|15-16'}, headers=headers(client))
            assert response.status_code == 200, response.data[:100]
            if format_name == 'xlsx':
                book = load_workbook(io.BytesIO(response.data), data_only=True)
                rows = [row for sheet in book for row in sheet.iter_rows(values_only=True)]
                assert sum(len(row) > 1 and row[1] == name for row in rows) == 3
                assert all('X' not in row for row in rows if name in row)
            else:
                with ZipFile(io.BytesIO(response.data)) as archive:
                    rows = [
                        row
                        for path in archive.namelist()
                        for row in csv.reader(io.StringIO(archive.read(path).decode('utf-8-sig')))
                        if name in row
                    ]
                    assert len(rows) == 3
                    assert all('X' not in row for row in rows)

    import_results(content)
    assert connection.execute('SELECT swimmer_id,event_key FROM planned_meet_entries WHERE planned_meet_id=?', (meet_id,)).fetchall() == []
    entries = client.get(f'/club/fmc/api/v1/meets/{meet_id}/entry-sheet').json['data']
    assert entries['entries'] == [{'swimmer_id': 1, 'event_key': '100 FR'}]
    assert entries['meet']['entry_count'] == entries['meet']['entered_swimmer_count'] == 1
    stale_save = client.post(entries_url, json={'entries': planned_entries}, headers=headers(client))
    assert stale_save.status_code == 403 and stale_save.json['error']['code'] == 'forbidden'
    assert_display('FMC Time Trial')
    revision = client.get(f'/club/fmc/api/v1/meets/{meet_id}').headers['ETag']
    renamed = client.patch(f'/club/fmc/api/v1/meets/{meet_id}', json={'name': TITLE, 'start_date': '2026-10-05', 'end_date': '2026-10-06'}, headers=headers(client, **{'If-Match': revision}))
    assert renamed.status_code == 200
    assert_display(TITLE)
    before = [tuple(row) for row in connection.execute('SELECT result_id,fact_key,time_seconds FROM main.result_facts ORDER BY result_id')]
    import_results(content + '\n')
    assert_display(TITLE)
    assert [tuple(row) for row in connection.execute('SELECT result_id,fact_key,time_seconds FROM main.result_facts ORDER BY result_id')] == before
    second_title = 'Speedo Age Group Championships'
    second_content = '\n'.join([build_b1_line(name=second_title, start_date='10022026', end_date='10032026'), *content.splitlines()[1:]])
    import_results(second_content)
    assert connection.execute('SELECT name FROM planned_meets WHERE planned_meet_id=?', (meet_id,)).fetchone()[0] == TITLE
    assert_display(TITLE)
    after = [tuple(row) for row in connection.execute('SELECT result_id,fact_key,time_seconds FROM main.result_facts ORDER BY result_id')]
    assert after[:len(before)] == before
    assert len(after) == len(before) + 1 and after[-1][2] == 51.23
    source = connection.execute('SELECT source_meet_name,meet_name FROM (SELECT p.meet_name AS source_meet_name,m.name AS meet_name FROM swimmer_meets p JOIN planned_meet_result_links l ON l.imported_meet_id=p.meet_id AND l.source_file=p.source_url JOIN planned_meets m USING(planned_meet_id) WHERE p.meet_name=?)', (second_title,)).fetchone()
    assert tuple(source) == (second_title, TITLE)
    assert resolve_standard_rule({'meet_name': TITLE, 'source_meet_name': second_title})['meet_level'] == 'age_group_champs'
    assert resolve_standard_rule({'meet_name': second_title, 'source_meet_name': TITLE}) is None
    raw = next(r for r in fetch_swimmer_detail_results(connection, 1) if r['source_meet_name'] == second_title)
    from swimresults.results.standards.service import classify_illinois_qualifiers
    expected_qualification = classify_illinois_qualifiers(raw, 'F')
    projected = client.get('/club/fmc/api/v1/athletes/1?roster_key=30:short').json['data']['results']
    swim = next(r for r in projected if r['meet_id'] == raw['meet_id'] and r['time_seconds'] == 51.23)
    assert {key: swim['current_comparison'][key] for key in expected_qualification} == expected_qualification
    assert swim['standards_basis']['recorded_age'] == 14
    assert swim['standards_basis']['age_group'] == '15-16'
    assert swim['standards_basis']['roster_key'] == '30:short'
    assert swim['illinois_age_label'] == '15-18'
    assert [(cut['meet_level'], cut['time'], cut['qualified']) for cut in swim['senior_cuts']] == [
        ('winter_senior_regional', '59.09', True), ('winter_senior_champs', '53.29', True),
    ]
    connection.close()


def test_linked_display_is_source_scoped_and_ambiguous_links_do_not_duplicate_results(populated):
    fixture, app, client = populated
    c = connect_results_db(fixture.db_path, club_slug='fmc')
    c.execute('''INSERT INTO results(swimmer_id,meet_id,season_id,swimmer_age,event_age,event_id,event_name,event_course,event_distance,event_stroke,num_legs,round_name,time_text,time_seconds,source_url)
        SELECT swimmer_id,meet_id,season_id,swimmer_age,event_age,event_id,event_name,event_course,event_distance,event_stroke,num_legs,round_name,time_text,time_seconds,'second.hy3'
        FROM results WHERE swimmer_id=1 AND event_stroke='1' ''')
    first = create_planned_meet(c, validate_meet_form({'name': 'Coach Alpha', 'start_date': '2026-03-18'}, timestamp='2026-10-13', actor='test'))
    second = create_planned_meet(c, validate_meet_form({'name': 'Coach Beta', 'start_date': '2026-03-18'}, timestamp='2026-10-13', actor='test'))
    link_imported_meet(c, planned_meet_id=first, imported_meet_id=10, source_file='https://example.com/api', linked_at='2026-10-13', actor='test')
    c.commit()

    def names():
        rows = fetch_swimmer_detail_results(c, 1)
        assert len(rows) == 3
        return {r['source_url']:r['meet_name'] for r in rows if r['event_stroke']=='1'}

    assert names() == {'https://example.com/api': 'Coach Alpha', 'second.hy3': 'Spring Invite'}
    link_imported_meet(c, planned_meet_id=second, imported_meet_id=10, source_file='second.hy3', linked_at='2026-10-13', actor='test')
    assert names() == {'https://example.com/api': 'Coach Alpha', 'second.hy3': 'Coach Beta'}
    link_imported_meet(c, planned_meet_id=second, imported_meet_id=10, source_file='https://example.com/api', linked_at='2026-10-13', actor='test')
    assert names() == {'https://example.com/api': 'Spring Invite', 'second.hy3': 'Coach Beta'}
    c.commit()
    install_club_namespace(c, 'rise', include_results_tables=True, include_hy3_tables=True)
    assert not c.execute('SELECT * FROM meet_display_contexts').fetchall()
    rise = create_planned_meet(c, validate_meet_form({'name': 'Other club title', 'start_date': '2026-03-18'}, timestamp='2026-10-13', actor='test'))
    link_imported_meet(c, planned_meet_id=rise, imported_meet_id=10, source_file='second.hy3', linked_at='2026-10-13', actor='test')
    assert c.execute('SELECT meet_name FROM meet_display_contexts').fetchone()[0] == 'Other club title'
    install_club_namespace(c, 'fmc', include_results_tables=True, include_hy3_tables=True)
    assert names() == {'https://example.com/api': 'Spring Invite', 'second.hy3': 'Coach Beta'}
    assert c.execute('SELECT DISTINCT meet_name FROM swimmer_meets WHERE meet_id=10').fetchone()[0] == 'Spring Invite'
    c.execute("UPDATE results SET time_text='51.01',time_seconds=51.01 WHERE source_url='second.hy3'")
    from swimresults.results.groups.repository import fetch_previous_best_rows
    winners = fetch_previous_best_rows(c, season_id=30, course_aliases=('Y',), swimmer_ids=(1,))
    assert [(r['event_stroke'], r['time_seconds'], r['meet_name'], r['meet_date']) for r in winners] == [
        ('1', 51.01, 'Coach Beta', '2026-03-18'),
        ('2', 57.10, 'Spring Invite', '2026-03-18'),
    ]
    assert all(r['source_meet_name'] == 'Spring Invite' and '_display_source_url' not in r for r in winners)
    c.close()


@pytest.mark.parametrize('current_name, linked, expected', [
    ('FMC Time Trial', True, TITLE),
    ('Coach selected title', True, 'Coach selected title'),
    ('FMC Time Trial', False, 'FMC Time Trial'),
])
def test_migration_39_repairs_only_the_verified_fmc_meet_and_preserves_all_facts(populated, current_name, linked, expected):
    fixture, app, client = populated
    c = connect_results_db(fixture.db_path, club_slug='fmc')
    c.execute("INSERT INTO planned_meets(planned_meet_id,name,start_date,course,status,created_at,created_by,updated_at) VALUES (11,?,'2026-10-02','Y','completed','2026-08-13','test','2026-10-12')", (current_name,))
    c.execute("INSERT INTO swimmer_meets(swimmer_id,meet_id,meet_name,meet_date,meet_url,source_url) VALUES (1,4135973059,?,'2026-10-02','','repair.hy3')", (TITLE,))
    if linked:
        c.execute("INSERT INTO planned_meet_result_links(planned_meet_id,imported_meet_id,source_file,linked_at,linked_by) VALUES (11,4135973059,'repair.hy3','2026-10-12','test')")
    c.execute("INSERT INTO main.club_meets(club_id,planned_meet_id,name,start_date,course,status,created_at,created_by,updated_at) SELECT club_id,11,'FMC Time Trial','2026-10-02','Y','completed','2026-08-13','test','2026-10-12' FROM main.clubs WHERE namespace_slug='rise'")
    from tests._test_data import restore_pre_standards_cache_schema
    restore_pre_standards_cache_schema(c)
    c.execute('DELETE FROM schema_version WHERE version=39')
    c.execute('DROP INDEX idx_meet_source_display')
    c.commit()
    tables = [r[0] for r in c.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT IN ('schema_version','club_meets') AND name NOT LIKE 'sqlite_%'")]
    columns = {table: ','.join('"' + row[1] + '"' for row in c.execute(f'PRAGMA main.table_info("{table}")')) for table in tables}
    before = {table: [tuple(r) for r in c.execute(f'SELECT * FROM main."{table}" ORDER BY rowid')] for table in tables}
    assert migrate_database(c) == LATEST_SCHEMA_VERSION - 38
    assert c.execute('SELECT name FROM planned_meets WHERE planned_meet_id=11').fetchone()[0] == expected
    assert c.execute("SELECT name FROM main.club_meets WHERE club_id=(SELECT club_id FROM main.clubs WHERE namespace_slug='rise') AND planned_meet_id=11").fetchone()[0] == 'FMC Time Trial'
    assert c.execute('SELECT meet_name FROM swimmer_meets WHERE meet_id=4135973059').fetchone()[0] == TITLE
    assert {table: [tuple(r) for r in c.execute(f'SELECT {columns[table]} FROM main."{table}" ORDER BY rowid')] for table in tables} == before
    assert c.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert not c.execute('PRAGMA foreign_key_check').fetchall()
    assert migrate_database(c) == 0
    c.close()


def test_inline_entry_changes_are_atomic_scoped_and_preserve_other_marks(meet_entry_snapshot):
    fixture, _, client, linked_id = meet_entry_snapshot
    url = '/club/fmc/api/v1/meets/entries'
    report = '/club/fmc/api/v1/reports/group-times?season=29:Y&gender=F&age_group=15-16'
    with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
        def plan(name, status='draft'):
            return create_planned_meet(connection, validate_meet_form(
                {'name': name, 'start_date': '2026-03-20', 'course': 'Y', 'status': status},
                timestamp='2026-03-01', actor='test'))

        first = plan('Empty meet')
        second = plan('Another meet')
        cancelled = plan('Cancelled', 'cancelled')
        connection.execute("""INSERT INTO planned_meet_entries
            (planned_meet_id,swimmer_id,event_key,entry_status,updated_at,updated_by)
            VALUES (?,2,'100 FR','entered','2026-03-01','test')""", (second,))
        connection.execute("UPDATE coach_accounts SET scope_gender='F' WHERE club_slug='fmc'")

    def visible_meets(path):
        data = client.get(path).json['data']
        return {row['planned_meet_id'] for row in data['athletes'][0]['meets']}

    assert first not in visible_meets(report)
    editing = client.get(report + '&edit_entries=1').json['data']
    assert set(editing['editable_meet_ids']) == {first, second}
    assert len(editing['columns']) == 18
    for athlete in editing['athletes']:
        ids = {meet['planned_meet_id'] for meet in athlete['meets']}
        assert {first, second, linked_id} <= ids
        assert cancelled not in ids

    def change(meet_id, event, entered=True, swimmer_id=1):
        return dict(planned_meet_id=meet_id, swimmer_id=swimmer_id, event_key=event, entered=entered)

    def saved():
        with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
            return [tuple(row) for row in connection.execute(
                """SELECT planned_meet_id, swimmer_id, event_key FROM planned_meet_entries
                   WHERE planned_meet_id IN (?,?) ORDER BY planned_meet_id, swimmer_id, event_key""",
                (first, second),
            )]

    payload = {'changes': [change(first, '50 FR'), change(second, '100 BK')]}
    request_headers = headers(client)
    for _ in range(2):
        response = client.post(url, json=payload, headers=request_headers)
        assert response.status_code == 200
        assert response.json['data'] == {'saved': 2, 'planned_meet_ids': [first, second]}
    expected = [(first, 1, '50 FR'), (second, 1, '100 BK'), (second, 2, '100 FR')]
    assert saved() == expected
    assert {first, second} <= visible_meets(report)
    clear = change(first, '50 FR', False)
    for invalid, status in [
        (change(linked_id, '100 FR'), 403),
        (change(cancelled, '100 FR'), 403),
        (change(second, '100 FR', False, 2), 400),
        (change(second, '999 ZZ'), 400),
        (clear, 400),
    ]:
        response = client.post(url, json={'changes': [clear, invalid]}, headers=headers(client))
        assert response.status_code == status
        assert saved() == expected
    assert client.post(url, json={'changes': [clear]}, headers=headers(client)).status_code == 200
    assert saved() == expected[1:]
    assert first not in visible_meets(report)
    assert first in visible_meets(report + '&edit_entries=1')
    with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
        link_imported_meet(connection, planned_meet_id=second, imported_meet_id=10,
                           source_file='late.hy3', linked_at='2026-03-21', actor='test')
    assert client.post(url, json=payload, headers=headers(client)).status_code == 403
    assert saved() == []


def test_inline_entry_roster_follows_meet_calendar_for_summer_yards(populated):
    from swimresults.meets.service import entry_meet_context

    fixture, _, client = populated
    fixture._configure_roster(season_id=29, course_type='long', swimmer_ids=(1,))
    with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
        meet_id = create_planned_meet(connection, validate_meet_form(
            {'name': 'Summer Yards', 'start_date': '2026-06-15', 'course': 'Y'},
            timestamp='2026-06-01', actor='test'))
        context = entry_meet_context(connection, meet_id)
    assert context['roster'] == 'long'
    assert context['season']['id'] == '29:Y'
    response = client.get('/club/fmc/api/v1/reports/group-times', query_string={
        'season': context['season']['id'], 'entry_roster': context['roster'],
        'age_group': '15-16', 'edit_entries': '1',
    })
    assert response.status_code == 200
    sheet = response.json['data']
    assert sheet['editable_meet_ids'] == [meet_id]
    assert sheet['filters']['course'] == 'SCY'
    assert sheet['filters']['season_label'] == '2025-2026 Long Course'
    assert [row['swimmer_id'] for row in sheet['athletes']] == [1]
    assert '100 IM' in sheet['columns']
    change = {'planned_meet_id': meet_id, 'swimmer_id': 1, 'event_key': '100 IM', 'entered': True}
    saved = client.post('/club/fmc/api/v1/meets/entries', json={'changes': [change]}, headers=headers(client))
    assert saved.status_code == 200
    assert client.get(f'/club/fmc/api/v1/meets/{meet_id}/entry-sheet').json['data']['entries'] == [
        {'swimmer_id': 1, 'event_key': '100 IM'},
    ]
