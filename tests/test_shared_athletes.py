import sqlite3
import pytest
from swimresults.athletes.transfers.service import transfer_athlete
from swimresults.platform.database import connect_results_db
from swimresults.platform.club_namespace import install_club_namespace
from swimresults.platform.schema import migrate_database
from swimresults.platform.schema import LATEST_SCHEMA_VERSION
from tests.test_cleanup_workflows import populated
from tests._test_data import connect_test_db
from tests._legacy import legacy_database
from swimresults.platform.legacy_namespace import install_club_namespace as install_legacy


def prepare_destination(fixture):
    connection = connect_test_db(fixture.db_path, club_slug='rise')
    connection.execute("""INSERT INTO team_rosters(name,roster_kind,season_id,course_type,owner_only,created_at,created_by,updated_at,updated_by)
        VALUES ('Destination season','seasonal',30,'short',0,'2026-08-01','test','2026-08-01','test')""")
    roster_id = connection.execute("SELECT team_roster_id FROM team_rosters WHERE season_id=30 AND course_type='short'").fetchone()[0]
    clubs = dict(connection.execute('SELECT slug,club_id FROM clubs'))
    connection.commit();connection.close()
    return {'source_club_id':clubs['fmc'],'destination_club_id':clubs['rise'],'swimmer_id':1,'roster_id':roster_id,
            'effective_date':'2026-09-06','history_policy':'existing'}


@pytest.mark.parametrize('policy',['none','existing'])
def test_transfer_keeps_single_identity_and_explicit_result_grants(populated,policy):
    fixture,app,client=populated
    values=prepare_destination(fixture);values['history_policy']=policy
    connection=connect_results_db(fixture.db_path,club_slug='fmc')
    before={t:connection.execute(f'SELECT count(*) FROM main.{t}').fetchone()[0] for t in ('athletes','result_facts')}
    origin=connection.execute('SELECT count(*) FROM results WHERE swimmer_id=1').fetchone()[0]
    saved_origin = [tuple(row) for row in connection.execute('SELECT * FROM season_age_assignments WHERE swimmer_id=1 ORDER BY team_roster_id')]
    result=transfer_athlete(connection,values,actor='system-owner')
    assert [tuple(row) for row in connection.execute('SELECT * FROM season_age_assignments WHERE swimmer_id=1 ORDER BY team_roster_id')] == saved_origin
    assert {t:connection.execute(f'SELECT count(*) FROM main.{t}').fetchone()[0] for t in before}==before
    assert connection.execute('SELECT count(*) FROM results WHERE swimmer_id=1').fetchone()[0]==origin
    install_club_namespace(connection,'rise',include_results_tables=True,include_hy3_tables=True)
    assert connection.execute('SELECT count(*) FROM swimmers').fetchone()[0]==1
    from swimresults.shared.ages import SeasonAgeAssignment
    from swimresults.shared.season import CourseSeason
    evidence = connection.execute('SELECT p.birth_date,s.imported_age FROM swimmers s LEFT JOIN swimmer_identity_profiles p USING(swimmer_id)').fetchone()
    assignment = connection.execute('SELECT assignment_json FROM season_age_assignments WHERE team_roster_id=? AND swimmer_id=?',(values['roster_id'],result['swimmer_id'])).fetchone()[0]
    assert SeasonAgeAssignment.from_json(assignment) == SeasonAgeAssignment.resolve(CourseSeason(30,'short'),evidence[0],evidence[1])
    assert connection.execute('SELECT count(*) FROM results').fetchone()[0]==(origin if policy=='existing' else 0)
    if policy=='existing':
        assert all(r[0].startswith('transfer://') for r in connection.execute('SELECT source_url FROM results'))
        assert connection.execute('SELECT count(*) FROM swimmer_meets').fetchone()[0]>0
    assert connection.execute('SELECT count(*) FROM team_roster_members WHERE swimmer_id=?',(result['swimmer_id'],)).fetchone()[0]==1
    viewer=app.test_client()
    token=fixture._csrf_token(viewer,'/login')
    assert viewer.post('/login',data={'csrf_token':token,'email':'example@example.com','password':'1234','next':'/club/rise/'}).status_code==302
    detail=viewer.get(f"/club/rise/api/v1/athletes/{result['swimmer_id']}?include=history,standards")
    assert detail.status_code==200
    assert len(detail.json['data']['results'])==(origin if policy=='existing' else 0)
    if policy=='existing':
        install_club_namespace(connection,'fmc',include_results_tables=True,include_hy3_tables=True)
        connection.execute('DELETE FROM results WHERE swimmer_id=1');connection.commit()
        install_club_namespace(connection,'rise',include_results_tables=True,include_hy3_tables=True)
        assert connection.execute('SELECT count(*) FROM results').fetchone()[0]==origin

    with pytest.raises(ValueError,match='already'):
        transfer_athlete(connection,values,actor='system-owner')
    assert not connection.execute('PRAGMA foreign_key_check').fetchall()
    connection.close()


def test_transfer_is_owner_only_and_requires_csrf(populated):
    fixture,app,client=populated
    values=prepare_destination(fixture)
    assert client.get('/admin/athletes/transfers').status_code in (302,403)
    assert client.post('/admin/athletes/transfers',data=values).status_code in (302,403)
    connection=connect_results_db(fixture.db_path,club_slug='fmc')
    connection.execute("UPDATE coach_accounts SET role='owner',is_active=1 WHERE email='example@example.com' AND club_slug='fmc'")
    account_id=connection.execute("SELECT coach_account_id FROM coach_accounts WHERE email='example@example.com' AND club_slug='fmc'").fetchone()[0]
    connection.commit();connection.close()
    with client.session_transaction() as session:
        session.clear();session.update(auth_role='admin',admin_email='example@example.com',admin_account_role='owner',admin_auth_source='database',coach_account_id=account_id)
    assert client.post('/admin/athletes/transfers',data={**values,'action':'confirm'}).status_code==400


@pytest.mark.parametrize('conflict',[False,True])
def test_trusted_identity_backfill_shares_facts_and_conflicts_stay_separate(tmp_path,conflict):
    connection=sqlite3.connect(tmp_path/'legacy.sqlite');connection.row_factory=sqlite3.Row
    legacy_database(connection)
    for namespace,swimmer_id in [('fmc',101),('rise',202)]:
        install_legacy(connection,namespace,include_results_tables=True,include_hy3_tables=True)
        connection.execute("""INSERT INTO swimmers(swimmer_id,name,gender,roster_page,roster_url,swimmer_url,last_seen_at,usaswimming_id)
            VALUES (?,'Shared Person','F',0,'','','2026-01-01','SHARED12345678')""",(swimmer_id,))
        connection.execute("INSERT INTO swimmer_identity_profiles VALUES (?,'Shared','Person','','2010-01-01','2026-01-01')",(swimmer_id,))
        if conflict and namespace=='rise':
            connection.execute("UPDATE swimmer_identity_profiles SET birth_date='2011-01-01' WHERE swimmer_id=?",(swimmer_id,))
        connection.execute("INSERT INTO swimmer_meets VALUES (?,11,'Shared Invite','2026-03-01','','fixture.hy3')",(swimmer_id,))
        connection.execute("INSERT INTO results(swimmer_id,meet_id,event_id,event_name,round_name,time_text,result_url,source_url) VALUES (?,11,'100free','100 Free','Finals','60.00','','fixture.hy3')",(swimmer_id,))
        connection.execute(f"INSERT INTO main.club_{namespace}__import_runs(source_kind,source_file,source_hash,mode,status,created_at,created_by) VALUES ('hy3','fixture.hy3','aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa','club','completed','2026-01-01','test')")
        connection.commit()
    migrate_database(connection)
    assert connection.execute('SELECT count(*) FROM athletes').fetchone()[0]==(2 if conflict else 1)
    assert connection.execute('SELECT count(*) FROM result_facts').fetchone()[0]==(2 if conflict else 1)
    assert connection.execute('SELECT count(*) FROM result_sources').fetchone()[0]==2
    for namespace,swimmer_id in [('fmc',101),('rise',202)]:
        install_club_namespace(connection,namespace,include_results_tables=True,include_hy3_tables=True)
        assert connection.execute('SELECT swimmer_id FROM results').fetchone()[0]==swimmer_id
    connection.close()


def test_failed_cutover_retains_legacy_rows_and_can_be_retried(tmp_path):
    connection=sqlite3.connect(tmp_path/'legacy.sqlite');connection.row_factory=sqlite3.Row
    legacy_database(connection)
    install_legacy(connection,'fmc',include_results_tables=True,include_hy3_tables=True)
    connection.execute("INSERT INTO results(swimmer_id,meet_id,event_id,event_name,time_text,source_url) VALUES (999,11,'free','Free','60','source')")
    connection.commit()
    with pytest.raises(sqlite3.IntegrityError):
        migrate_database(connection)
    assert connection.execute('SELECT max(version) FROM schema_version').fetchone()[0]==28
    assert connection.execute('SELECT count(*) FROM main.club_fmc__results').fetchone()[0]==1
    assert not connection.execute("SELECT 1 FROM sqlite_master WHERE name='result_facts'").fetchone()
    # Finish the missing relationship explicitly and retry the same real upgrade.
    connection.execute("INSERT INTO main.club_fmc__swimmers(swimmer_id,name,gender,roster_page,roster_url,swimmer_url,last_seen_at) VALUES (999,'Recovered Swimmer','F',0,'','','2026-01-01')")
    connection.commit()
    assert migrate_database(connection)==LATEST_SCHEMA_VERSION - 28
    assert connection.execute('SELECT count(*) FROM main.result_facts').fetchone()[0]==1
    connection.close()


def test_unlinked_source_review_is_on_admin_console(populated):
    fixture,app,client=populated
    connection=connect_results_db(fixture.db_path,club_slug='fmc')
    connection.execute("UPDATE coach_accounts SET role='owner',is_active=1 WHERE email='example@example.com' AND club_slug='fmc'")
    account_id=connection.execute("SELECT coach_account_id FROM coach_accounts WHERE email='example@example.com' AND club_slug='fmc'").fetchone()[0]
    connection.commit();connection.close()
    with client.session_transaction() as session:
        session.clear();session.update(auth_role='admin',admin_email='example@example.com',admin_account_role='owner',admin_auth_source='database',coach_account_id=account_id)
    admin_page = client.get('/admin/')
    assert b'Unlinked Results' in admin_page.data
    assert b'/club/fmc/meets/orphan-results' in admin_page.data
    assert b'Unlinked Results' not in client.get('/club/fmc/').data
    assert b'Review unlinked result sources' not in client.get('/club/fmc/meets').data
    assert client.get('/club/fmc/meets/orphan-results').status_code==200


def test_transfer_does_not_turn_dob_projection_into_imported_evidence(populated):
    from swimresults.imports.repository import upsert_identity_profile
    fixture, _, _ = populated
    values = prepare_destination(fixture)
    with connect_results_db(fixture.db_path,club_slug='fmc') as connection:
        upsert_identity_profile(connection,1,first_name='Alice',last_name='Example',preferred_name='',birth_date='2010-01-17',updated_at='2026-10-17')
        connection.execute('UPDATE swimmers SET imported_age=NULL WHERE swimmer_id=1')
        current = tuple(connection.execute('SELECT swimmer_age,imported_age,age_source FROM swimmers WHERE swimmer_id=1').fetchone())
        assert current[1:] == (None,'dob')
        connection.commit()
        transferred = transfer_athlete(connection,values,actor='system-owner')
        install_club_namespace(connection,'rise',include_results_tables=True,include_hy3_tables=True)
        assert tuple(connection.execute('SELECT swimmer_age,imported_age,age_source FROM swimmers WHERE swimmer_id=?',(transferred['swimmer_id'],)).fetchone()) == current
