from copy import deepcopy
from dataclasses import replace
from datetime import date
import json
import sqlite3

import pytest

from swimresults.platform.database import connect_results_db
from swimresults.results.standards import repository
from swimresults.results.standards.service import list_standard_sets, save_standard_set, standard_set_detail
from swimresults.runtime.factory import create_app
from swimresults.shared.ages import SeasonAgeAssignment
from swimresults.shared.commands import CommandError
from swimresults.shared.historical_standards import HistoricalAgeGroup, HistoricalSwimContext
from swimresults.shared.season import meet_season_id_for_date
from swimresults.shared.standard_applicability import StandardApplicability, standards_for_season
from tests import test_webapp as webapp_fixture


@pytest.fixture
def standards_case():
    fixture = webapp_fixture.WebAppTests(methodName='runTest')
    fixture.setUp()
    fixture._configure_roster(season_id=29, course_type='short', swimmer_ids=(1,))
    app = create_app(fixture.db_path)
    from flask import request
    from swimresults.platform.request_db import get_results_db
    statements = []
    app.extensions['test_standard_sql'] = statements
    @app.before_request
    def capture_queries():
        if request.path.startswith('/club/fmc/api/v1/'):
            get_results_db().set_trace_callback(statements.append)
    client = app.test_client()
    fixture._coach_login(client)
    connection = connect_results_db(fixture.db_path, club_slug='fmc')
    yield fixture, app, client, connection
    connection.close()
    fixture.tearDown()


def correction(connection, *, first=29, last=29):
    original = next(item for item in list_standard_sets(connection) if item['name'] == 'USA Swimming Motivational Standards')
    original = standard_set_detail(connection, original['standard_set_id'])
    tables = deepcopy(original['tables'])
    tab = next(tab for tab in tables if (tab['age_group'], tab['gender'], tab['course']) == ('15-16', 'F', 'SCY'))
    for row in tab['rows']:
        if row['label'] in {'AAAA', 'AAA', 'AA'}:
            row['times']['100 FR'] = {'AAAA': '39.00', 'AAA': '40.00', 'AA': '55.00'}[row['label']]
    return {'name': 'Club corrected standards', 'copy_from': original['standard_set_id'], 'copy_revision': original['revision'],
            'applies_from_season': first, 'applies_through_season': last, 'tables': tables}


def result_cell(client):
    response = client.get('/club/fmc/api/v1/reports/group-times?season=29:Y&gender=F&age_group=15-16')
    assert response.status_code == 200
    cells = []
    def walk(value):
        if isinstance(value, dict):
            if value.get('time_text') == '52.10' and 'standard_label' in value:
                cells.append(value)
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)
    walk(response.json)
    assert len(cells) == 1
    return cells[0]


def test_exact_reported_swim_reclassifies_and_retains_facts_and_published_archive(standards_case):
    fixture, _, client, connection = standards_case
    facts = connection.execute('SELECT * FROM main.result_facts').fetchall()
    reference = connection.execute('SELECT * FROM main.time_standards').fetchall()
    assert result_cell(client)['standard_label'] == 'AAA'
    created = save_standard_set(connection, correction(connection), actor='coach:test')
    cell = result_cell(client)
    assert (cell['time_text'], cell['standard_label'], cell['standard_appearance']['color']) == ('52.10', 'AA', '#cfe2f3')
    assert cell['standards_basis'] == {'kind': 'current_comparison'}
    detail = client.get('/club/fmc/api/v1/athletes/1?include=history,standards&roster_key=29:short').json['data']
    swim = next(row for row in detail['results'] if row['time_text'] == '52.10')
    assert swim['standard_label'] == 'AA'
    assert swim['standards_basis']['recorded_age'] == 15
    assert swim['standards_basis']['club_versions'][0]['standard_set_id'] == created['standard_set_id']
    assert connection.execute('SELECT * FROM main.result_facts').fetchall() == facts
    assert connection.execute('SELECT * FROM main.time_standards').fetchall() == reference
    saved = standard_set_detail(connection, created['standard_set_id'])
    changed = deepcopy(saved)
    tab = next(t for t in changed['tables'] if (t['age_group'], t['gender'], t['course']) == ('15-16','F','SCY'))
    next(row for row in tab['rows'] if row['label'] == 'AAA')['times']['100 FR'] = '53.00'
    save_standard_set(connection, changed, standard_set_id=created['standard_set_id'], actor='coach:test')
    assert result_cell(client)['standard_label'] == 'AAA'
    history = repository.revision_history(connection, created['standard_set_id'])
    assert [row['revision'] for row in history] == [2, 1]
    assert json.loads(history[-1]['snapshot_json'])['tables'] == saved['tables']
    with pytest.raises(sqlite3.IntegrityError, match='immutable'):
        connection.execute('DELETE FROM standard_revisions WHERE standard_set_id=?', (created['standard_set_id'],))
    connection.rollback()


def test_recorded_date_selects_correction_at_season_boundaries(standards_case):
    _, _, _, connection = standards_case
    from swimresults.results.standards.cache import _cache, with_standards_connection
    from swimresults.results.standards.history import classify_historical_swim

    save_standard_set(connection, correction(connection))

    @with_standards_connection
    def classify(scoped_connection, row, context):
        return classify_historical_swim(row, 'F', context=context)

    for day, expected in (('2025-08-31', 'AAA'), ('2025-09-01', 'AA'), ('2026-08-31', 'AA'), ('2026-09-01', 'AAA')):
        row = {'meet_date': day, 'swimmer_age': 15, 'event_name': '100 Y Free', 'event_course': 'Y',
               'event_distance': 100, 'event_stroke': '1', 'time_seconds': 52.1, 'competition_age': 17}
        context = HistoricalSwimContext.from_result(row)
        saved = SeasonAgeAssignment.resolve(context.course_season, None, 15)
        context = replace(context, age_group=HistoricalAgeGroup.resolve(context.course_season, saved))
        for selected_roster_year in (28, 29, 30):
            with standards_for_season(selected_roster_year):
                result = classify(connection, row, context)
                assert result['standard_label'] == expected
                assert result['standards_basis']['recorded_age'] == 15
                assert result['standards_basis']['swim_date'] == day
                assert result['standards_basis']['roster_key'] == context.course_season.key
        assert StandardApplicability(29, 29).contains(meet_season_id_for_date(date.fromisoformat(day))) == (expected == 'AA')
    assert len(_cache.resolve(connection).historical) == 3


def test_new_version_splits_range_atomically_and_overlaps_fail_closed(standards_case):
    _, _, client, connection = standards_case
    created = save_standard_set(connection, correction(connection, last=None))
    original = standard_set_detail(connection, created['standard_set_id'])
    payload = {'name': original['name'], 'tables': original['tables'], 'copy_from': original['standard_set_id'],
               'copy_revision': original['revision'], 'new_version': True,
               'applies_from_season': 30, 'applies_through_season': None}
    next_version = save_standard_set(connection, payload)
    assert standard_set_detail(connection, created['standard_set_id'])['applies_through_season'] == 29
    assert result_cell(client)['standard_label'] == 'AA'
    next_detail = standard_set_detail(connection, next_version['standard_set_id'])
    with pytest.raises(CommandError, match='overlap'):
        save_standard_set(connection, {**next_detail, 'applies_from_season': 29}, standard_set_id=next_version['standard_set_id'])
    assert standard_set_detail(connection, next_version['standard_set_id'])['revision'] == 1
    with pytest.raises(sqlite3.IntegrityError, match='overlap'):
        connection.execute('UPDATE standard_sets SET applies_from_season=29 WHERE standard_set_id=?', (next_version['standard_set_id'],))
    connection.rollback()
    with pytest.raises(CommandError, match='source standard changed'):
        save_standard_set(connection, payload)


def test_invalid_ranges_types_and_cross_club_ids_are_rejected(standards_case):
    _, _, _, connection = standards_case
    payload = correction(connection)
    for first,last in [(30,29),(True,29),('29',29),(-97,None),(None,204)]:
        with pytest.raises(CommandError):
            save_standard_set(connection, {**payload,'applies_from_season':first,'applies_through_season':last})
    assert not [item for item in list_standard_sets(connection) if not item['reference_source']]
    created = save_standard_set(connection,payload)
    fixture_path = connection.execute('PRAGMA database_list').fetchone()[2]
    other = connect_results_db(fixture_path,club_slug='rise')
    try:
        assert repository.revision_history(other,created['standard_set_id']) == []
        with pytest.raises(CommandError,match='not found'):
            standard_set_detail(other,created['standard_set_id'])
    finally:
        other.close()


def test_split_rolls_back_when_a_later_version_would_overlap(standards_case):
    _, _, _, connection = standards_case
    first = save_standard_set(connection,correction(connection,first=29,last=31))
    original = standard_set_detail(connection,first['standard_set_id'])
    save_standard_set(connection,{'name':original['name'],'tables':original['tables'],
        'copy_from':original['standard_set_id'],'copy_revision':original['revision'],'new_version':True,
        'applies_from_season':32,'applies_through_season':None})
    before = repository.revision_history(connection,first['standard_set_id'])
    with pytest.raises(CommandError,match='overlap'):
        save_standard_set(connection,{'name':original['name'],'tables':original['tables'],
            'copy_from':original['standard_set_id'],'copy_revision':original['revision'],'new_version':True,
            'applies_from_season':30,'applies_through_season':None})
    assert standard_set_detail(connection,first['standard_set_id'])['applies_through_season'] == 31
    assert repository.revision_history(connection,first['standard_set_id']) == before


def test_migration_is_atomic_preserves_every_old_value_and_backfills_exact_revision(standards_case):
    fixture, _, _, connection = standards_case
    from swimresults.platform.migrations import _execute_migration_sql
    from swimresults.platform.schema import migrate_database
    from swimresults.shared.paths import MIGRATIONS_DIR
    from tests._test_data import restore_pre_standard_versions_schema

    created = save_standard_set(connection,correction(connection,first=None,last=None))
    restore_pre_standard_versions_schema(connection)
    names = [row[0] for row in connection.execute("SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    columns = {name: ','.join('"'+row[1]+'"' for row in connection.execute(f'PRAGMA table_info("{name}")')) for name in names}
    before = {name: connection.execute(f'SELECT * FROM main."{name}" ORDER BY rowid').fetchall() for name in names}
    sql = (MIGRATIONS_DIR/'1.18.0+042_standard_season_versions.sql').read_text()
    with pytest.raises(sqlite3.OperationalError):
        _execute_migration_sql(connection,sql+'\nSELECT * FROM missing_migration_table;',42)
    assert {name:connection.execute(f'SELECT * FROM main."{name}" ORDER BY rowid').fetchall() for name in names} == before
    assert migrate_database(connection) == 2
    for name in names:
        if name == 'standards_state':
            state = connection.execute('SELECT * FROM main.standards_state').fetchone()
            assert state['database_uuid'] == before[name][0]['database_uuid']
            assert state['epoch'] == before[name][0]['epoch'] + len(before['time_standards'])
        elif name != 'schema_version':
            assert connection.execute(f'SELECT {columns[name]} FROM main."{name}" ORDER BY rowid').fetchall() == before[name], name
    baseline = connection.execute('SELECT snapshot_json,action FROM club_standard_revisions WHERE standard_set_id=?',(created['standard_set_id'],)).fetchone()
    assert baseline['action'] == 'baseline'
    snapshot = json.loads(baseline['snapshot_json'])
    assert snapshot['applies_from_season'] is None and snapshot['applies_through_season'] is None
    def scoped_tables(tables):
        return {(tab['age_group'],tab['gender'],tab['course']):tab['rows'] for tab in tables}
    assert scoped_tables(snapshot['tables']) == scoped_tables(correction_after_migration(fixture,created['standard_set_id']))
    assert not connection.execute('PRAGMA foreign_key_check').fetchall()
    assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert migrate_database(connection) == 0


def correction_after_migration(fixture,standard_set_id):
    connection=connect_results_db(fixture.db_path,club_slug='fmc')
    try:
        return standard_set_detail(connection,standard_set_id)['tables']
    finally:
        connection.close()


def test_result_reads_never_load_revision_history_and_reuse_compiled_corrections(standards_case):
    fixture, app, client, connection = standards_case
    statements=app.extensions['test_standard_sql']
    save_standard_set(connection,correction(connection))
    assert result_cell(client)['standard_label']=='AA'
    statements.clear()
    assert result_cell(client)['standard_label']=='AA'
    assert not any('standard_revisions' in sql or 'FROM standard_tables' in sql or 'FROM main.time_standards' in sql for sql in statements)


def test_correction_survives_live_reference_refresh_and_direct_service_reads(standards_case):
    from swimresults.athletes.service import fetch_swimmer_detail
    from swimresults.results.standards.history import published_editions
    from swimresults.results.standards.cache import _cache

    _, _, client, connection = standards_case
    save_standard_set(connection, correction(connection))
    before = next(row for row in fetch_swimmer_detail(connection, 1, roster_key='29:short')['results'] if row['time_text']=='52.10')
    assert before['standard_label']=='AA'
    current=next(edition.source for edition, _ in published_editions() if edition.family=='national' and edition.applies_on(date(2026,3,18)))
    connection.execute('UPDATE main.time_standards SET source=? WHERE source=?',('future-national-reference', current))
    connection.commit()
    assert result_cell(client)['standard_label']=='AA'
    snapshot=_cache.resolve(connection)
    # The explicit correction still masks its archived published series after seed replacement.
    national, _, _=snapshot.historical_lookups(meet_season_id_for_date(date(2026,3,18)),15,'Female','100 FR','SCY')
    assert next(cut['seconds'] for cuts in national.values() for cut in cuts if cut['label']=='AAA')==40.0


def test_migration_rejects_ambiguous_existing_applied_copies_without_changing_schema(standards_case):
    from tests._test_data import restore_pre_standard_versions_schema
    from swimresults.platform.schema import migrate_database
    _, _, _, connection=standards_case
    created=save_standard_set(connection,correction(connection))
    restore_pre_standard_versions_schema(connection)
    connection.execute('INSERT INTO club_standard_sets(club_id,standard_set_id,name,replaces_standard_set_id,enabled,removed,revision) SELECT club_id,?,name,replaces_standard_set_id,enabled,removed,revision FROM club_standard_sets WHERE standard_set_id=?',('competing-version',created['standard_set_id']))
    connection.commit()
    before=connection.execute('SELECT * FROM club_standard_sets ORDER BY standard_set_id').fetchall()
    with pytest.raises(sqlite3.IntegrityError,match='standard_versions_must_not_overlap'):
        migrate_database(connection)
    assert connection.execute('SELECT * FROM club_standard_sets ORDER BY standard_set_id').fetchall()==before
    assert connection.execute('SELECT max(version) FROM schema_version').fetchone()[0]==41


def test_disable_reapply_and_delete_reclassify_without_erasing_revisions(standards_case):
    _, _, client, connection=standards_case
    facts=connection.execute('SELECT * FROM main.result_facts').fetchall()
    created=save_standard_set(connection,correction(connection))
    set_id=created['standard_set_id']
    assert result_cell(client)['standard_label']=='AA'
    disabled=save_standard_set(connection,{'revision':1,'enabled':False},standard_set_id=set_id,action='apply')
    assert disabled['revision']==2 and result_cell(client)['standard_label']=='AAA'
    enabled=save_standard_set(connection,{'revision':2,'enabled':True},standard_set_id=set_id,action='apply')
    assert enabled['revision']==3 and result_cell(client)['standard_label']=='AA'
    save_standard_set(connection,{'revision':3},standard_set_id=set_id,action='delete')
    assert result_cell(client)['standard_label']=='AAA'
    assert [r['action'] for r in repository.revision_history(connection,set_id)]==['delete','apply','apply','save']
    with pytest.raises(CommandError,match='not found'):
        standard_set_detail(connection,set_id)
    assert connection.execute('SELECT * FROM main.result_facts').fetchall()==facts


@pytest.mark.parametrize('source_prefix', ['usa_', 'illinois_age_group:'])
def test_global_and_club_scopes_share_stored_seasons_and_only_club_is_editable(standards_case, source_prefix):
    from swimresults.shared.commands import CommandError
    _, _, _, connection = standards_case
    original = next(item for item in list_standard_sets(connection)
                    if (item.get('reference_source') or '').startswith(source_prefix))
    for source in original['sources']:
        connection.execute('UPDATE main.time_standards SET applies_from_season=29,applies_through_season=31 WHERE source=?', (source,))
    connection.commit()
    global_item = standard_set_detail(connection, original['standard_set_id'])
    assert (global_item['scope'], global_item['applies_from_season'], global_item['applies_through_season']) == ('global', 29, 31)
    assert global_item['applicability_label'] == StandardApplicability(29, 31).label
    with pytest.raises(CommandError) as error:
        save_standard_set(connection, {**global_item, 'applies_from_season': 28}, standard_set_id=global_item['standard_set_id'])
    assert error.value.status == 403
    with pytest.raises(CommandError) as error:
        save_standard_set(connection, {'revision': global_item['revision'], 'enabled': False, 'applies_from_season': 28},
                          standard_set_id=global_item['standard_set_id'], action='apply')
    assert error.value.status == 403
    created = save_standard_set(connection, {**global_item, 'name': 'Editable club copy', 'copy_from': global_item['standard_set_id'],
                                           'copy_revision': global_item['revision']})
    club_item = standard_set_detail(connection, created['standard_set_id'])
    assert (club_item['scope'], club_item['applies_from_season'], club_item['applies_through_season']) == ('club', 29, 31)
    save_standard_set(connection, {**club_item, 'applies_from_season': 28}, standard_set_id=club_item['standard_set_id'])
    assert standard_set_detail(connection, club_item['standard_set_id'])['applies_from_season'] == 28
    assert standard_set_detail(connection, global_item['standard_set_id'])['applies_from_season'] == 29


@pytest.mark.parametrize('family', ['national', 'illinois'])
def test_global_rows_use_stored_seasons_without_source_name_or_year_rules(standards_case, family):
    from swimresults.results.standards.cache import StandardsCache
    _, _, _, connection = standards_case
    source = connection.execute('SELECT source FROM main.time_standards WHERE family=? LIMIT 1', (family,)).fetchone()[0]
    count = connection.execute('SELECT count(*) FROM main.time_standards WHERE source=?', (source,)).fetchone()[0]
    connection.execute("UPDATE main.time_standards SET source='arbitrary-source',source_season='unrelated display text',applies_from_season=29,applies_through_season=30 WHERE source=?", (source,))
    connection.commit()
    snapshot = StandardsCache().resolve(connection)
    for season, expected in ((28, 0), (29, count), (30, count), (31, 0)):
        selected = [row for row in snapshot.for_season(season).rows if row['source'] == 'arbitrary-source']
        assert len(selected) == expected
        assert all((row['applies_from_season'], row['applies_through_season']) == (29, 30) for row in selected)
    connection.execute("UPDATE main.time_standards SET applies_from_season=NULL,applies_through_season=NULL WHERE source='arbitrary-source'")
    connection.commit()
    unbounded = StandardsCache().resolve(connection)
    assert len([row for row in unbounded.for_season(0).rows if row['source'] == 'arbitrary-source']) == count


def test_global_season_migration_is_additive_atomic_and_idempotent(standards_case):
    from swimresults.platform.migrations import _execute_migration_sql
    from swimresults.platform.schema import migrate_database
    from swimresults.shared.paths import MIGRATIONS_DIR
    from tests._test_data import restore_pre_global_standard_seasons_schema
    _, _, _, connection = standards_case
    club = save_standard_set(connection, correction(connection))
    facts = connection.execute('SELECT * FROM main.result_facts').fetchall()
    restore_pre_global_standard_seasons_schema(connection)
    old_columns = [row[1] for row in connection.execute('PRAGMA table_info(time_standards)')]
    old_rows = connection.execute('SELECT * FROM time_standards ORDER BY standard_id').fetchall()
    sql = (MIGRATIONS_DIR / '1.19.0+043_shared_standard_seasons.sql').read_text()
    with pytest.raises(sqlite3.OperationalError):
        _execute_migration_sql(connection, sql + '\nSELECT * FROM missing_migration_table;', 43)
    assert [row[1] for row in connection.execute('PRAGMA table_info(time_standards)')] == old_columns
    assert connection.execute('SELECT * FROM time_standards ORDER BY standard_id').fetchall() == old_rows
    assert migrate_database(connection) == 1
    assert connection.execute('SELECT ' + ','.join(old_columns) + ' FROM time_standards ORDER BY standard_id').fetchall() == old_rows
    global_item = next(item for item in list_standard_sets(connection) if (item.get('reference_source') or '').startswith('usa_'))
    assert (global_item['applies_from_season'], global_item['applies_through_season']) == (28, 31)
    assert standard_set_detail(connection, club['standard_set_id'])['applies_from_season'] == 29
    assert connection.execute('SELECT * FROM main.result_facts').fetchall() == facts
    with pytest.raises(sqlite3.IntegrityError, match='Invalid standards season range'):
        connection.execute('UPDATE time_standards SET applies_from_season=32,applies_through_season=31')
    connection.rollback()
    assert migrate_database(connection) == 0
    assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
    assert not connection.execute('PRAGMA foreign_key_check').fetchall()
