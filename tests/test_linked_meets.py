import csv
import io
from zipfile import ZipFile

import pytest
from openpyxl import load_workbook

from swimresults.platform.database import connect_results_db
from swimresults.platform.schema import migrate_database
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
    connection.execute("INSERT INTO planned_meet_entries(planned_meet_id,swimmer_id,event_key,entry_status,updated_at,updated_by) VALUES (?,2,'100 FR','entered','2026-10-01','test')", (meet_id,))
    connection.commit()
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
        assert rows[1]['cells']['100 FR']['time_text'] == '51.23'
        assert rows[2]['cells']['100 FR']['time_text'] == 'X'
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
        for format_name in ('xlsx', 'csv'):
            response = client.post(f'/club/fmc/spreadsheet/export/results/{format_name}', data={**form, 'export_group': 'F|15-16'}, headers=headers(client))
            assert response.status_code == 200, response.data[:100]
            if format_name == 'xlsx':
                book = load_workbook(io.BytesIO(response.data), data_only=True)
                rows = [row for sheet in book for row in sheet.iter_rows(values_only=True)]
                assert sum(len(row) > 1 and row[1] == name for row in rows) == 3
            else:
                with ZipFile(io.BytesIO(response.data)) as archive:
                    assert sum(sum(name in row for row in csv.reader(io.StringIO(archive.read(path).decode('utf-8-sig')))) for path in archive.namelist()) == 3

    import_results(content)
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
    assert {key: swim[key] for key in expected_qualification} == expected_qualification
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
    c.execute('DELETE FROM schema_version WHERE version=39')
    c.execute('DROP INDEX idx_meet_source_display')
    c.commit()
    tables = [r[0] for r in c.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT IN ('schema_version','club_meets') AND name NOT LIKE 'sqlite_%'")]
    before = {table: [tuple(r) for r in c.execute(f'SELECT * FROM main."{table}" ORDER BY rowid')] for table in tables}
    assert migrate_database(c) == 1
    assert c.execute('SELECT name FROM planned_meets WHERE planned_meet_id=11').fetchone()[0] == expected
    assert c.execute("SELECT name FROM main.club_meets WHERE club_id=(SELECT club_id FROM main.clubs WHERE namespace_slug='rise') AND planned_meet_id=11").fetchone()[0] == 'FMC Time Trial'
    assert c.execute('SELECT meet_name FROM swimmer_meets WHERE meet_id=4135973059').fetchone()[0] == TITLE
    assert {table: [tuple(r) for r in c.execute(f'SELECT * FROM main."{table}" ORDER BY rowid')] for table in tables} == before
    assert c.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert not c.execute('PRAGMA foreign_key_check').fetchall()
    assert migrate_database(c) == 0
    c.close()
